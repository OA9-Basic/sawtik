import os, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

MODELS_DIR = r"D:\fasttts\models"
os.makedirs(MODELS_DIR, exist_ok=True)

FILES = [
    ("handy-computer/cohere-transcribe-arabic-07-2026-gguf", "cohere-transcribe-arabic-07-2026-Q5_K_M.gguf"),
    ("handy-computer/nemotron-3.5-asr-streaming-0.6b-gguf", "nemotron-3.5-asr-streaming-0.6b-Q8_0.gguf"),
    ("handy-computer/silero-vad-v6.2-gguf", "silero-vad-v6.2-F32.gguf"),
    ("handy-computer/lang-id-voxlingua107-ecapa-gguf", "lang-id-voxlingua107-ecapa-Q8_0.gguf"),
    ("handy-computer/whisper-large-v3-turbo-gguf", "whisper-large-v3-turbo-Q5_K_M.gguf"),
    ("handy-computer/qwen3-asr-1.7b-gguf", "Qwen3-ASR-1.7B-Q5_K_M.gguf"),
    ("handy-computer/moonshine-base-ar-gguf", "moonshine-base-ar-Q8_0.gguf"),
]

def get(repo, name):
    dst = os.path.join(MODELS_DIR, name)
    if os.path.exists(dst) and os.path.getsize(dst) > 1000:
        print("skip", name, flush=True)
        return
    url = f"https://huggingface.co/{repo}/resolve/main/{name}?download=true"
    tmp = dst + ".part"
    for attempt in range(3):
        try:
            t0 = time.time()
            with urllib.request.urlopen(url, timeout=60) as r, open(tmp, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                done = 0
                while True:
                    buf = r.read(1 << 20)
                    if not buf:
                        break
                    f.write(buf)
                    done += len(buf)
                os.replace(tmp, dst)
            print(f"OK {name} {done/1e6:.0f}MB in {time.time()-t0:.0f}s", flush=True)
            return
        except Exception as e:
            print("ERR", name, attempt, e, flush=True)
            time.sleep(3)
    print("FAILED", name, flush=True)

with ThreadPoolExecutor(max_workers=3) as ex:
    list(ex.map(lambda a: get(*a), FILES))
print("ALL DONE", flush=True)
