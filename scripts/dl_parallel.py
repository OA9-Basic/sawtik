"""Parallel-range downloader for Hugging Face (slow single-connection networks)."""
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

CHUNK = 8 * 1024 * 1024
WORKERS = 16
UA = {"User-Agent": "Mozilla/5.0"}


def head_size(url: str) -> int:
    req = urllib.request.Request(url, method="HEAD", headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return int(r.headers["Content-Length"]), r.geturl()


def fetch(url: str, start: int, end: int, path: str, tries: int = 6) -> int:
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={**UA, "Range": f"bytes={start}-{end - 1}"})
            with urllib.request.urlopen(req, timeout=90) as r:
                data = r.read()
            if len(data) != end - start:
                raise IOError(f"short read {len(data)} != {end - start}")
            with open(path, "r+b") as f:
                f.seek(start)
                f.write(data)
            return len(data)
        except Exception as e:
            if attempt == tries - 1:
                raise
            time.sleep(1.5 * (attempt + 1))
    return 0


def download(url: str, dst: str) -> None:
    total, final_url = head_size(url)
    if os.path.exists(dst) and os.path.getsize(dst) == total:
        print(f"skip {os.path.basename(dst)}", flush=True)
        return
    print(f"start {os.path.basename(dst)} {total/1e6:.0f}MB", flush=True)
    with open(dst, "wb") as f:
        f.truncate(total)
    ranges = [(s, min(s + CHUNK, total)) for s in range(0, total, CHUNK)]
    done = 0
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = [ex.submit(fetch, final_url, s, e, dst) for s, e in ranges]
        for fut in as_completed(futs):
            done += fut.result()
            if done % (CHUNK * 4) < CHUNK:
                el = time.time() - t0
                print(f"  {done/1e6:7.1f}/{total/1e6:.0f}MB  {done/el/1e3:6.0f}KB/s", flush=True)
    print(f"DONE {os.path.basename(dst)} in {time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    m = r"D:\fasttts\models"
    files = [
        ("handy-computer/nemotron-3.5-asr-streaming-0.6b-gguf", "nemotron-3.5-asr-streaming-0.6b-Q8_0.gguf"),
        ("handy-computer/cohere-transcribe-arabic-07-2026-gguf", "cohere-transcribe-arabic-07-2026-Q5_K_M.gguf"),
        ("handy-computer/whisper-large-v3-turbo-gguf", "whisper-large-v3-turbo-Q5_K_M.gguf"),
        ("handy-computer/qwen3-asr-1.7b-gguf", "Qwen3-ASR-1.7B-Q5_K_M.gguf"),
    ]
    only = sys.argv[1:] if len(sys.argv) > 1 else None
    for repo, name in files:
        if only and not any(o in name for o in only):
            continue
        dst = os.path.join(m, name)
        try:
            download(f"https://huggingface.co/{repo}/resolve/main/{name}", dst)
        except Exception as e:
            print("ERR", name, e, flush=True)
    print("ALL DONE", flush=True)
