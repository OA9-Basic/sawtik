"""Dictation state machine: record -> stream preview -> final text -> paste.

Everything slow (model load, inference, opening the mic, streaming) runs off the
GUI thread; the GUI thread only flips state and paints.
"""
from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal

from . import config, inject, textproc
from .audio import Recorder, trim_silence
from .config import HISTORY_PATH, Settings
from .engines import AsrResult, Engine, StreamHandle

IDLE = "idle"
STARTING = "starting"
RECORDING = "recording"
FINISHING = "finishing"


@dataclass
class HistoryEntry:
    ts: float
    text: str
    language: str
    seconds: float
    rtf: float
    mode: str


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(str)


class _TranscribeTask(QRunnable):
    def __init__(self, engine: Engine, pcm: np.ndarray, mode: str):
        super().__init__()
        self.engine = engine
        self.pcm = pcm
        self.mode = mode
        self.signals = _Signals()

    def run(self) -> None:
        try:
            lang = self.engine.resolve_language(self.pcm, self.mode)
            if self.mode == "mixed" and not lang:
                lang = "ar"
            res = self.engine.transcribe(self.pcm, lang)
            self.signals.done.emit(res)
        except Exception as e:  # noqa: BLE001
            self.signals.failed.emit(f"{type(e).__name__}: {e}")


class _StartSignals(QObject):
    ok = Signal()
    failed = Signal(str)


class _RecorderStartTask(QRunnable):
    def __init__(self, recorder: Recorder):
        super().__init__()
        self.recorder = recorder
        self.signals = _StartSignals()

    def run(self) -> None:
        try:
            self.recorder.start()
            self.signals.ok.emit()
        except Exception as e:  # noqa: BLE001
            self.signals.failed.emit(str(e))


class _FeedSignals(QObject):
    text = Signal(str)
    failed = Signal(str)


class _StreamFeeder(threading.Thread):
    """Feeds recorded audio to the streaming model without touching the GUI thread."""

    def __init__(self, stream: StreamHandle, recorder: Recorder, signals: _FeedSignals):
        super().__init__(daemon=True)
        self.stream = stream
        self.recorder = recorder
        self.signals = signals
        self._stop = threading.Event()
        self._index = 0
        self._last = ""

    def run(self) -> None:
        while not self._stop.wait(0.15):
            try:
                chunk, _ = self.recorder.snapshot_from(self._index)
                if not len(chunk):
                    continue
                self._index += len(chunk)
                text = self.stream.feed(chunk)
                if text and text != self._last:
                    self._last = text
                    self.signals.text.emit(text)
            except Exception as e:  # noqa: BLE001
                self.signals.failed.emit(str(e))
                return

    def stop(self) -> None:
        self._stop.set()


class Controller(QObject):
    state_changed = Signal(str)
    partial = Signal(str)
    final = Signal(str)
    level = Signal(float)
    error = Signal(str)
    recorded_seconds = Signal(float)
    history_changed = Signal()

    def __init__(self, settings: Settings, engine: Engine, parent=None):
        super().__init__(parent)
        self.s = settings
        self.engine = engine
        self.recorder = Recorder(settings.sample_rate, settings.input_device)
        self.state = IDLE
        self._stream: StreamHandle | None = None
        self._feeder: _StreamFeeder | None = None
        self._feed_signals: _FeedSignals | None = None
        self._toggle_mode = False
        self._pool = QThreadPool.globalInstance()
        self._tasks: set = set()
        self._busy = False
        self._pending_stop = False
        self._last_partial = ""
        self._warned_silent = False
        self._max_level = 0.0

        self._tick = QTimer(self)
        self._tick.setInterval(100)
        self._tick.timeout.connect(self._on_tick)

        self._max_timer = QTimer(self)
        self._max_timer.setSingleShot(True)
        self._max_timer.timeout.connect(self.stop_recording)

    # -- public API -------------------------------------------------------
    def set_settings(self, s: Settings) -> None:
        self.s = s
        self.recorder.device = s.input_device
        self.recorder.sample_rate = s.sample_rate

    def toggle(self) -> None:
        if self.state == IDLE:
            self.start_recording(toggle=True)
        elif self.state in (RECORDING, STARTING):
            self.stop_recording()

    def start_recording(self, toggle: bool = False) -> None:
        if self.state != IDLE:
            return
        if self._busy:
            self.partial.emit("… لسه بيفرّغ اللي قبله")
            return
        self._toggle_mode = toggle
        self._pending_stop = False
        self._last_partial = ""
        self._warned_silent = False
        self._max_level = 0.0
        self._set_state(STARTING)
        self.partial.emit("")
        task = _RecorderStartTask(self.recorder)
        self._tasks.add(task)

        def ok():
            self._tasks.discard(task)
            if self.state != STARTING:
                return
            self._set_state(RECORDING)
            if self.s.play_beep:
                inject.beep_async("start")
            self._tick.start()
            self._max_timer.start(self.s.max_record_s * 1000)
            self._start_stream()
            if self._pending_stop:
                self.stop_recording()

        def failed(msg):
            self._tasks.discard(task)
            self._set_state(IDLE)
            self.error.emit(msg)
            inject.beep_async("error")

        task.signals.ok.connect(ok)
        task.signals.failed.connect(failed)
        self._pool.start(task)

    def stop_recording(self) -> None:
        if self.state == STARTING:
            self._pending_stop = True
            return
        if self.state != RECORDING:
            return
        self._tick.stop()
        self._max_timer.stop()
        pcm = self.recorder.stop()
        if self.s.play_beep:
            inject.beep_async("stop")
        self._stop_stream()
        if len(pcm) < self.s.sample_rate * (self.s.min_record_ms / 1000):
            self._set_state(IDLE)
            self.partial.emit("")
            return
        pcm = trim_silence(pcm, self.s.sample_rate)
        self._set_state(FINISHING)
        self._run_final(pcm)

    def cancel(self) -> None:
        if self.state in (RECORDING, STARTING):
            self._tick.stop()
            self._max_timer.stop()
            self.recorder.cancel()
            self._stop_stream()
            self._set_state(IDLE)
            self.partial.emit("")

    def retranscribe(self, pcm: np.ndarray, mode: str | None = None) -> None:
        if self.state != IDLE or self._busy:
            return
        self._set_state(FINISHING)
        self._run_final(pcm, mode)

    # -- hotkey handlers ---------------------------------------------------
    def on_tap(self) -> None:
        self.toggle()

    def on_hold_start(self) -> None:
        if self.state == RECORDING and self._toggle_mode:
            self.stop_recording()
        else:
            self.start_recording(toggle=False)

    def on_hold_end(self) -> None:
        if self.state == STARTING or (self.state == RECORDING and not self._toggle_mode):
            self.stop_recording()

    # -- internals ---------------------------------------------------------
    def _set_state(self, state: str) -> None:
        self.state = state
        self.state_changed.emit(state)

    def _start_stream(self) -> None:
        if self.s.language in ("ar", "en"):
            lang = self.s.language
        elif self.s.language == "mixed":
            lang = "ar"
        else:
            lang = None
        self._stream = self.engine.open_stream(lang)
        if self._stream is None:
            return
        self._feed_signals = _FeedSignals(self)
        self._feed_signals.text.connect(self._on_partial_text)
        self._feed_signals.failed.connect(lambda _msg: self._stop_stream())
        self._feeder = _StreamFeeder(self._stream, self.recorder, self._feed_signals)
        self._feeder.start()

    def _stop_stream(self) -> None:
        if self._feeder is not None:
            self._feeder.stop()
            self._feeder = None
        if self._stream is not None:
            try:
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def _on_partial_text(self, text: str) -> None:
        if text and text != self._last_partial:
            self._last_partial = text
            self.partial.emit(text)

    def _on_tick(self) -> None:
        lvl = self.recorder.level
        self._max_level = max(self._max_level, lvl)
        if (not self._warned_silent and self.recorder.seconds > 1.5
                and self._max_level < 0.004):
            self._warned_silent = True
            self.error.emit("المايك مش بيبعت صوت — راجع إعدادات الصوت في الويندوز أو اختار مايك تاني من الإعدادات")
        self.level.emit(min(1.0, lvl * 9))
        self.recorded_seconds.emit(self.recorder.seconds)
        if self._stream is None and self.engine.ready("nemotron"):
            self._start_stream()
        if (self._toggle_mode and self.s.auto_stop_silence
                and self.recorder.seconds > 1.0 and self.recorder.silence_seconds() * 1000 > self.s.silence_ms):
            self.stop_recording()

    def _run_final(self, pcm: np.ndarray, mode: str | None = None) -> None:
        self._busy = True
        task = _TranscribeTask(self.engine, pcm, mode or self.s.language)
        self._tasks.add(task)

        def done(res):
            self._tasks.discard(task)
            self._on_done(res, pcm)

        def failed(msg):
            self._tasks.discard(task)
            self._on_failed(msg)

        task.signals.done.connect(done)
        task.signals.failed.connect(failed)
        self._pool.start(task)

    def _on_done(self, res: AsrResult, pcm: np.ndarray) -> None:
        self._busy = False
        text = textproc.clean(res.text)
        self._set_state(IDLE)
        if not text:
            self.error.emit("مسمعتش كلام واضح — جرّب تاني")
            return
        self.partial.emit("")
        self.final.emit(text)
        try:
            if self.s.auto_paste:
                inject.paste_via_clipboard(text, self._set_clipboard)
            elif self.s.keep_clipboard:
                self._set_clipboard(text)
        except Exception:
            pass
        self._append_history(text, res, len(pcm) / self.s.sample_rate)
        if self.s.play_beep:
            inject.beep_async("done")

    def _on_failed(self, msg: str) -> None:
        self._busy = False
        self._set_state(IDLE)
        self.error.emit(msg)
        if self.s.play_beep:
            inject.beep_async("error")

    def _set_clipboard(self, text: str) -> None:
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.clipboard().setText(text)

    def _append_history(self, text: str, res: AsrResult, audio_s: float) -> None:
        entry = {
            "ts": time.time(),
            "text": text,
            "language": res.language,
            "audio_s": round(audio_s, 2),
            "infer_s": round(res.seconds, 2),
            "rtf": round(res.rtf, 2),
        }
        try:
            with open(HISTORY_PATH, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass
        self.history_changed.emit()


def load_history(limit: int = 200) -> list[HistoryEntry]:
    if not HISTORY_PATH.exists():
        return []
    rows: list[HistoryEntry] = []
    try:
        with open(HISTORY_PATH, encoding="utf-8") as f:
            for line in f:
                try:
                    d = json.loads(line)
                except Exception:
                    continue
                rows.append(HistoryEntry(
                    ts=d.get("ts", 0), text=d.get("text", ""), language=d.get("language", ""),
                    seconds=d.get("audio_s") or 0, rtf=d.get("rtf") or 0, mode="",
                ))
    except Exception:
        return []
    return rows[-limit:][::-1]
