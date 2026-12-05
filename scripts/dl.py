"""Resumable parallel-range downloader with chunk ledger."""
import json
import os
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

CHUNK = 4 * 1024 * 1024
WORKERS = 14
UA = {"User-Agent": "Mozilla/5.0"}
_lock = threading.Lock()


def head(url):
    req = urllib.request.Request(url, method="HEAD", headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return int(r.headers["Content-Length"]), r.geturl()


def fetch(url, start, end, path, tries=8):
    want = end - start
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={**UA, "Range": f"bytes={start}-{end - 1}"})
            with urllib.request.urlopen(req, timeout=120) as r:
                data = r.read()
            if len(data) != want:
                raise IOError(f"short read {len(data)} != {want}")
            with _lock:
                with open(path, "r+b") as f:
                    f.seek(start)
                    f.write(data)
            return start, want
        except Exception:
            if attempt == tries - 1:
                raise
            time.sleep(2 + attempt)


def download(repo, name, dst_dir, skip_done=frozenset()):
    url = f"https://huggingface.co/{repo}/resolve/main/{name}"
    total, final_url = head(url)
    dst = os.path.join(dst_dir, name)
    if os.path.exists(dst) and os.path.getsize(dst) == total:
        print(f"skip {name}", flush=True)
        return True
    part = dst + ".part"
    ledger_path = dst + ".chunks.json"
    starts = list(range(0, total, CHUNK))
    done = set()
    if os.path.exists(ledger_path) and os.path.exists(part) and os.path.getsize(part) == total:
        try:
            done = set(json.load(open(ledger_path)))
        except Exception:
            done = set()
    if not done:
        with open(part, "wb") as f:
            f.truncate(total)
    todo = [(s, min(s + CHUNK, total)) for s in starts if s not in done]
    print(f"start {name} {total/1e6:.0f}MB ({len(todo)}/{len(starts)} chunks left)", flush=True)
    t0 = time.time()
    got = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = {ex.submit(fetch, final_url, s, e, part): s for s, e in todo}
        for n, fut in enumerate(as_completed(futs), 1):
            s, nbytes = fut.result()
            got += nbytes
            with _lock:
                done.add(s)
                if n % 8 == 0 or n == len(todo):
                    json.dump(sorted(done), open(ledger_path, "w"))
            if n % 25 == 0:
                el = time.time() - t0
                print(f"  {len(done)}/{len(starts)} chunks  {got/el/1e3:.0f}KB/s", flush=True)
    os.replace(part, dst)
    if os.path.exists(ledger_path):
        os.remove(ledger_path)
    print(f"DONE {name} {total/1e6:.0f}MB in {time.time()-t0:.0f}s", flush=True)
    return True


if __name__ == "__main__":
    m = r"D:\fasttts\models"
    files = [
        ("handy-computer/nemotron-3.5-asr-streaming-0.6b-gguf", "nemotron-3.5-asr-streaming-0.6b-Q8_0.gguf"),
        ("handy-computer/cohere-transcribe-arabic-07-2026-gguf", "cohere-transcribe-arabic-07-2026-Q5_K_M.gguf"),
        ("handy-computer/whisper-large-v3-turbo-gguf", "whisper-large-v3-turbo-Q5_K_M.gguf"),
        ("handy-computer/qwen3-asr-1.7b-gguf", "Qwen3-ASR-1.7B-Q5_K_M.gguf"),
    ]
    only = sys.argv[1:]
    for repo, name in files:
        if only and not any(o in name for o in only):
            continue
        for attempt in range(3):
            try:
                if download(repo, name, m):
                    break
            except Exception as e:
                print("ERR", name, attempt, e, flush=True)
                time.sleep(3)
    print("ALL DONE", flush=True)
