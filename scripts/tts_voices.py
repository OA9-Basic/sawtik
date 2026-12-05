"""Generate VoxCPM2 samples with different voice presets, post-processed like the app."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import tts  # noqa: E402

TEXT = "أهلاً بيك يا صاحبي، أنا صوتك الجديد، واقدر أقرا لك أي كلام عربي أو إنجليزي بسرعة ووضوح."

PRESETS = {
    "current": ("", 2.0),
    "male": ("A young Egyptian man, friendly and natural, calm", 0.0),
    "female": ("A young Egyptian woman, friendly and natural, warm", 0.0),
    "narrator": ("A middle-aged Egyptian male narrator, deep but clear", -1.0),
}


def main():
    outdir = Path("samples/tts/voices")
    outdir.mkdir(parents=True, exist_ok=True)
    for name, (desc, pitch) in PRESETS.items():
        engine = tts.EgyptianTTS(threads=10, speed=1.2, pitch=pitch, voice_desc=desc)
        out = outdir / f"{name}.wav"
        t0 = time.perf_counter()
        ok = engine._synth(TEXT, "ar", out)
        print(f"{name}: {time.perf_counter()-t0:.1f}s ok={ok} "
              f"{out.stat().st_size//1024 if out.exists() else 0} KB")


if __name__ == "__main__":
    main()
