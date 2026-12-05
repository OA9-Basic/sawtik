"""Headless end-to-end: transcribe a wav through the controller, check clipboard/history."""
import sys
import time
import wave

import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from app import config
from app.config import Settings
from app.controller import Controller
from app.engines import Engine

cfg = config.load_settings()
cfg.auto_paste = False
cfg.keep_clipboard = True
cfg.play_beep = False
cfg.overlay = False

app = QApplication(sys.argv)
eng = Engine(cfg)
ctl = Controller(cfg, eng)

with wave.open("data/testSTTarabicwithenglish.wav", "rb") as w:
    pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0

out = {}


def on_final(text):
    out["text"] = text
    QTimer.singleShot(300, snapshot)


def snapshot():
    out["clip"] = app.clipboard().text()
    app.quit()


def on_err(msg):
    out["err"] = msg
    QTimer.singleShot(100, app.quit)


ctl.final.connect(on_final)
ctl.error.connect(on_err)
ctl.retranscribe(pcm, "mixed")
QTimer.singleShot(60000, app.quit)
t0 = time.perf_counter()
app.exec()
print("elapsed", round(time.perf_counter() - t0, 1))
print("err", out.get("err"))
print("text", out.get("text"))
print("clipboard match", out.get("clip") == out.get("text"))
hist = config.HISTORY_PATH.read_text(encoding="utf-8").strip().splitlines()
print("history lines", len(hist), "last ok", out.get("text", "")[:20] in hist[-1])
eng.close()
