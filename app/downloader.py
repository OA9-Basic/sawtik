"""Resumable parallel model downloader with progress callbacks."""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable

CHUNK = 4 * 1024 * 1024
WORKERS = 14
UA = {"User-Agent": "Mozilla/5.0"}


class DownloadCancelled(Exception):
    pass


def _head(url: str) -> tuple[int, str]:
    req = urllib.request.Request(url, method="HEAD", headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return int(r.headers["Content-Length"]), r.geturl()


def _fetch(url: str, start: int, end: int, path: str, cancel: threading.Event, tries: int = 8) -> int:
    want = end - start
    for attempt in range(tries):
        if cancel.is_set():
            raise DownloadCancelled()
        try:
            req = urllib.request.Request(url, headers={**UA, "Range": f"bytes={start}-{end - 1}"})
            with urllib.request.urlopen(req, timeout=120) as r:
                data = r.read()
            if len(data) != want:
                raise IOError(f"short read {len(data)} != {want}")
            with open(path, "r+b") as f:
                f.seek(start)
                f.write(data)
            return want
        except DownloadCancelled:
            raise
        except Exception:
            if attempt == tries - 1:
                raise
            time.sleep(2 + attempt)
    return 0


def download_file(
    repo: str,
    filename: str,
    dst_dir: Path,
    progress: Callable[[int, int], None] | None = None,
    cancel: threading.Event | None = None,
) -> Path:
    cancel = cancel or threading.Event()
    url = f"https://huggingface.co/{repo}/resolve/main/{filename}"
    total, final_url = _head(url)
    dst = Path(dst_dir) / filename
    if dst.exists() and dst.stat().st_size == total:
        if progress:
            progress(total, total)
        return dst
    dst_dir.mkdir(parents=True, exist_ok=True)
    part = dst.with_suffix(dst.suffix + ".part")
    ledger = dst.with_suffix(dst.suffix + ".chunks.json")
    done: set[int] = set()
    if ledger.exists() and part.exists() and part.stat().st_size == total:
        try:
            done = set(json.loads(ledger.read_text()))
        except Exception:
            done = set()
    if not done:
        with open(part, "wb") as f:
            f.truncate(total)
    starts = list(range(0, total, CHUNK))
    todo = [(s, min(s + CHUNK, total)) for s in starts if s not in done]
    lock = threading.Lock()
    got = sum(min(CHUNK, total - s) for s in done)

    def report() -> None:
        if progress:
            progress(got, total)

    report()
    try:
        with ThreadPoolExecutor(max_workers=WORKERS) as ex:
            futs = {ex.submit(_fetch, final_url, s, e, str(part), cancel): s for s, e in todo}
            for n, fut in enumerate(as_completed(futs), 1):
                got += fut.result()
                with lock:
                    done.add(futs[fut])
                    if n % 8 == 0 or n == len(todo):
                        ledger.write_text(json.dumps(sorted(done)))
                if n % 4 == 0 or n == len(todo):
                    report()
    except DownloadCancelled:
        raise
    os.replace(part, dst)
    if ledger.exists():
        ledger.unlink()
    report()
    return dst


def download_url(
    url: str,
    dst: Path,
    progress: Callable[[int, int], None] | None = None,
    cancel: threading.Event | None = None,
) -> Path:
    """Parallel-range download of an arbitrary URL."""
    cancel = cancel or threading.Event()
    total, final_url = _head(url)
    dst = Path(dst)
    if dst.exists() and dst.stat().st_size == total:
        if progress:
            progress(total, total)
        return dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_suffix(dst.suffix + ".part")
    with open(part, "wb") as f:
        f.truncate(total)
    starts = list(range(0, total, CHUNK))
    todo = [(s, min(s + CHUNK, total)) for s in starts]
    got = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = {ex.submit(_fetch, final_url, s, e, str(part), cancel): s for s, e in todo}
        for n, fut in enumerate(as_completed(futs), 1):
            got += fut.result()
            if progress and (n % 4 == 0 or n == len(todo)):
                progress(got, total)
    os.replace(part, dst)
    return dst


def download_bytes(url: str, dst: Path, progress: Callable[[int, int], None] | None = None) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".part")
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        got = 0
        while True:
            buf = r.read(256 * 1024)
            if not buf:
                break
            f.write(buf)
            got += len(buf)
            if progress:
                progress(got, total)
    os.replace(tmp, dst)
    return dst
