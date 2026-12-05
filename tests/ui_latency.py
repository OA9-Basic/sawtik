"""Measure GUI event-loop stalls during startup, recording and transcription."""
import statistics
import sys
import time
import wave

import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from app import config
from app.ui.theme import QSS
from app.ui.window import MainWindow

app = QApplication(sys.argv)
app.setStyleSheet(QSS)
cfg = config.load_settings()
cfg.play_beep = False
w = MainWindow(cfg)
w.move(-3000, -3000)
w.show()

gaps = []
last = [time.perf_counter()]
stop = [False]


def tick():
    now = time.perf_counter()
    gaps.append((now - last[0]) * 1000)
    last[0] = now


probe = QTimer()
probe.timeout.connect(tick)
probe.start(20)


def phase_recording():
    gaps.clear()
    w.controller.start_recording(toggle=True)
    QTimer.singleShot(4000, phase_transcribe)


def phase_transcribe():
    w.controller.stop_recording()
    QTimer.singleShot(12000, phase_report)


def phase_report():
    vals = sorted(gaps)
    print(f"ticks={len(vals)} max_gap={max(vals):.1f}ms p95={vals[int(len(vals)*0.95)-1]:.1f}ms median={statistics.median(vals):.1f}ms")
    print("state", w.controller.state)
    app.quit()


QTimer.singleShot(6000, phase_recording)
app.exec()
