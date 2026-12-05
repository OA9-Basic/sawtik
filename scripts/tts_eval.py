"""Objective TTS check: synthesize, transcribe with Cohere, report round-trip WER.

Usage:  python scripts/tts_eval.py [egyptian|chatterbox|piper] [speaker.wav] [speaker text]
"""
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import transcribe_cpp as tc  # noqa: E402

from app import tts  # noqa: E402
from app.config import MODELS_DIR  # noqa: E402
from scripts.eval_fleurs import edit_distance, normalize  # noqa: E402

SAMPLES = {
    "ar": "أهلاً بيك، أنا بجرب الصوت الجديد بتاع التطبيق ده، وعايز أشوف الكلام واضح ولا لأ.",
    "en": "Hello there, this is a quick test of the new voice engine, let's see how clear it sounds.",
    "mixed": "طيب دلوقتي هجرب أقول حاجة زي open the browser and search on YouTube.",
}


def wer(ref, hyp):
    r, h = normalize(ref).split(), normalize(hyp).split()
    return 100 * edit_distance(r, h) / max(1, len(r)), r, h


def synth(engine, text, lang, out):
    t0 = time.perf_counter()
    ok = engine._synth(text, lang, out)
    return time.perf_counter() - t0, ok


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "egyptian"
    speaker = sys.argv[2] if len(sys.argv) > 2 else ""
    speaker_text = sys.argv[3] if len(sys.argv) > 3 else ""
    if mode == "piper":
        engine = tts.PiperTTS("ar_JO-kareem-medium", "en_US-lessac-medium")
    elif mode == "chatterbox":
        engine = tts.ChatterboxTTS(threads=10, speaker_wav=speaker, speaker_text=speaker_text)
    else:
        engine = tts.EgyptianTTS(threads=10, speaker_wav=speaker, speaker_text=speaker_text)

    asr = tc.Model(str(MODELS_DIR / "cohere-transcribe-arabic-07-2026-Q5_K_M.gguf"), backend="cpu")
    sess = asr.session()
    outdir = Path("data/tts_eval")
    outdir.mkdir(parents=True, exist_ok=True)
    for lang, text in SAMPLES.items():
        out = outdir / f"{mode}_{lang}.wav"
        el, ok = synth(engine, text, lang, out)
        if not ok or not out.exists():
            print(f"{lang}: FAILED to synthesize ({el:.1f}s)")
            continue
        data, sr = sf.read(out, dtype="float32")
        if data.ndim > 1:
            data = data.mean(axis=1)
        if sr != 16000:
            n = int(len(data) * 16000 / sr)
            data = np.interp(np.linspace(0, len(data) - 1, n), np.arange(len(data)), data).astype(np.float32)
        dur = len(data) / 16000
        hyp = sess.run(data, language="en" if lang == "en" else "ar").text
        w, r, h = wer(text, hyp)
        print(f"{lang}: synth={el:.1f}s audio={dur:.1f}s rtf={el/max(dur,0.01):.2f}x WER={w:.1f}%")
        print("   HYP:", hyp)
    sess.close()
    asr.close()


if __name__ == "__main__":
    main()
