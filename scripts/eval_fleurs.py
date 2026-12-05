"""Evaluate a GGUF ASR model on FLEURS ar_eg (or any tsv+wav dir) with WER/CER."""
import argparse
import os
import sys
import time
import wave

import numpy as np

import transcribe_cpp as tc

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_wav(path):
    try:
        import soundfile as sf
        data, sr = sf.read(path, dtype="float32", always_2d=False)
        if data.ndim > 1:
            data = data.mean(axis=1)
        if sr != 16000:
            n = int(round(len(data) * 16000 / sr))
            data = np.interp(np.linspace(0, len(data) - 1, n), np.arange(len(data)), data).astype(np.float32)
        return data.astype(np.float32, copy=False)
    except Exception:
        import wave
        with wave.open(path, "rb") as w:
            raw = w.readframes(w.getnframes())
        return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def load_tsv(path):
    refs = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 2:
                continue
            refs[parts[1]] = parts[2] if len(parts) > 2 else ""
    return refs


def normalize(text):
    import re
    import unicodedata
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[\u064B-\u0652\u0670\u0640]", "", text)  # diacritics + tatweel
    text = text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي").replace("ة", "ه")
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip().lower()
    return text


def edit_distance(a, b):
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def score(refs, hyps):
    tot_w = tot_wd = tot_c = tot_cd = 0
    for ref, hyp in zip(refs, hyps):
        r, h = normalize(ref).split(), normalize(hyp).split()
        tot_w += len(r)
        tot_wd += edit_distance(r, h)
        r2, h2 = normalize(ref).replace(" ", ""), normalize(hyp).replace(" ", "")
        tot_c += len(r2)
        tot_cd += edit_distance(r2, h2)
    return 100 * tot_wd / max(tot_w, 1), 100 * tot_cd / max(tot_c, 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--tsv", default=os.path.join(ROOT, "data", "fleurs_ar_test.tsv"))
    ap.add_argument("--audio-dir", default=os.path.join(ROOT, "data", "fleurs_ar", "test"))
    ap.add_argument("--lang", default="ar")
    ap.add_argument("--backend", default="cpu")
    ap.add_argument("--limit", type=int, default=40)
    args = ap.parse_args()

    refs_by_file = load_tsv(args.tsv)
    wavs = sorted(f for f in os.listdir(args.audio_dir) if f.endswith(".wav"))[: args.limit]
    model = tc.Model(args.model, backend=args.backend)
    sess = model.session()
    hyp, ref, times, durs = [], [], [], []
    t0 = time.time()
    for i, fn in enumerate(wavs, 1):
        pcm = read_wav(os.path.join(args.audio_dir, fn))
        t = time.perf_counter()
        res = sess.run(pcm, language=args.lang)
        times.append(time.perf_counter() - t)
        durs.append(len(pcm) / 16000)
        hyp.append(res.text)
        ref.append(refs_by_file.get(fn, ""))
        if i % 10 == 0:
            print(f"  {i}/{len(wavs)}", flush=True)
    wer, cer = score(ref, hyp)
    audio_s = sum(durs)
    print(f"\nMODEL {os.path.basename(args.model)}  backend={model.backend}")
    print(f"n={len(wavs)}  audio={audio_s:.1f}s  total={time.time()-t0:.1f}s  RTF={audio_s/sum(times):.1f}x")
    print(f"WER={wer:.2f}%  CER={cer:.2f}%")
    for r, h in list(zip(ref, hyp))[:3]:
        print("REF:", r[:160])
        print("HYP:", h[:160])
    sess.close()
    model.close()


if __name__ == "__main__":
    main()
