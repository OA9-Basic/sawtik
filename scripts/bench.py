"""Benchmark transcribe.cpp models on a WAV file.

Usage:
    python scripts/bench.py data/testSTT.wav [--lang ar] [--backend auto|cpu|vulkan] [--models name,name]
"""
import argparse
import os
import sys
import time
import wave

import numpy as np

import transcribe_cpp as tc

MODELS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models")


def read_wav(path: str) -> np.ndarray:
    with wave.open(path, "rb") as w:
        assert w.getnchannels() == 1, "mono only"
        assert w.getframerate() == 16000, f"need 16k, got {w.getframerate()}"
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("wav")
    ap.add_argument("--lang", default="ar")
    ap.add_argument("--backend", default="auto")
    ap.add_argument("--models", default="")
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--threads", type=int, default=0)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    pcm = read_wav(args.wav)
    dur = len(pcm) / 16000.0
    print(f"audio: {args.wav}  {dur:.2f}s  samples={len(pcm)}")

    files = sorted(f for f in os.listdir(MODELS_DIR) if f.endswith(".gguf") and not f.startswith("silero"))
    if args.models:
        wanted = [w.strip().lower() for w in args.models.split(",")]
        files = [f for f in files if any(w in f.lower() for w in wanted)]

    results = []
    for fn in files:
        path = os.path.join(MODELS_DIR, fn)
        try:
            t0 = time.perf_counter()
            model = tc.Model(path, backend=args.backend)
            load_s = time.perf_counter() - t0
            caps = model.capabilities
            langs = list(caps.languages or ())
            hint = args.lang
            if hint and hint not in langs:
                hint = next((c for c in langs if c.lower().startswith(hint.lower() + "-")), None)
            sess = model.session(n_threads=args.threads)
            kwargs = {"language": hint} if hint else {}
            sess.run(np.zeros(16000, dtype=np.float32), **kwargs)  # warmup (1s silence)
            best = None
            for _ in range(args.runs):
                t0 = time.perf_counter()
                res = sess.run(pcm, **kwargs)
                el = time.perf_counter() - t0
                best = el if best is None else min(best, el)
            rtf = dur / best if best else 0
            print(f"\n=== {fn}")
            print(f"    backend={model.backend} dev={model.device} arch={model.arch} load={load_s:.2f}s")
            print(f"    time={best:.2f}s  RTF={rtf:.1f}x  (timings mel={res.timings.mel_ms:.0f} enc={res.timings.encode_ms:.0f} dec={res.timings.decode_ms:.0f} ms)")
            print(f"    lang={res.language!r} caps(stream={caps.supports_streaming} langdetect={caps.supports_language_detect} translate={caps.supports_translate})")
            print(f"    TEXT: {res.text}")
            results.append((fn, best, rtf, res.text))
            sess.close()
            model.close()
        except Exception as e:
            print(f"\n=== {fn}\n    FAILED: {type(e).__name__}: {e}")

    print("\n\n=== SUMMARY (best wall time) ===")
    for fn, t, rtf, text in sorted(results, key=lambda r: r[1]):
        print(f"{rtf:7.1f}x  {t:6.2f}s  {fn}")

    if args.out:
        import json
        payload = {
            "audio": args.wav,
            "lang": args.lang,
            "backend": args.backend,
            "results": [{"model": fn, "seconds": t, "rtf": rtf, "text": text} for fn, t, rtf, text in results],
        }
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
