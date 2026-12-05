"""Streaming smoke test: feed a wav in 100 ms chunks and print live text."""
import sys
import time
import wave

import numpy as np

import transcribe_cpp as tc

wav = sys.argv[1] if len(sys.argv) > 1 else "data/testSTT.wav"
model_path = sys.argv[2] if len(sys.argv) > 2 else "models/nemotron-3.5-asr-streaming-0.6b-Q8_0.gguf"

with wave.open(wav, "rb") as w:
    pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0

m = tc.Model(model_path, backend="cpu")
s = m.session()
t0 = time.perf_counter()
stream = s.stream(language="ar-AR")
chunk = 1600
updates = []
for i in range(0, len(pcm), chunk):
    u = stream.feed(pcm[i:i + chunk])
    txt = stream.text()
    if u.result_changed:
        updates.append((round((i + chunk) / 16000, 1), txt.display))
final = stream.finalize()
txt = stream.text()
el = time.perf_counter() - t0
print(f"updates: {len(updates)}")
for t, s_ in updates[-6:]:
    print(f"  {t:5.1f}s  {s_[:90]}")
print(f"\nFINAL ({el:.2f}s, {len(pcm)/16000/el:.1f}x):\n{txt.display}")
stream.reset()
s.close()
m.close()
