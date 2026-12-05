"""Microphone capture with level metering and silence tracking."""
from __future__ import annotations

import threading
import time

import numpy as np
import sounddevice as sd


class Recorder:
    """Thread-safe 16 kHz mono recorder accumulating float32 frames."""

    def __init__(self, sample_rate: int = 16000, device: int | None = None):
        self.sample_rate = sample_rate
        self.device = device
        self._frames: list[np.ndarray] = []
        self._lock = threading.Lock()
        self._stream: sd.InputStream | None = None
        self._recording = False
        self._level = 0.0
        self._last_voice = 0.0
        self._started_at = 0.0
        self._total = 0
        self._max_samples = sample_rate * 60 * 30
        self._actual_rate = sample_rate

    # -- lifecycle --------------------------------------------------------
    def start(self) -> None:
        if self._recording:
            return
        with self._lock:
            self._frames = []
            self._level = 0.0
            self._total = 0
            self._last_voice = time.monotonic()
        self._open_stream()
        self._recording = True
        self._started_at = time.monotonic()

    def _open_stream(self) -> None:
        tried: list[tuple[int, int]] = []
        for rate in (self.sample_rate, 48000, 44100):
            try:
                self._stream = sd.InputStream(
                    samplerate=rate,
                    channels=1,
                    dtype="float32",
                    blocksize=int(rate * 0.05),
                    device=self.device,
                    callback=self._callback,
                )
                self._stream.start()
                self._actual_rate = rate
                return
            except Exception:
                tried.append((rate, 0))
                self._stream = None
        raise RuntimeError(f"Could not open microphone (tried {tried})")

    def _callback(self, indata, frames, time_info, status) -> None:  # noqa: ANN001
        block = indata[:, 0].copy()
        if self._actual_rate != self.sample_rate:
            block = _resample(block, self._actual_rate, self.sample_rate)
        rms = float(np.sqrt(np.mean(block * block) + 1e-12))
        with self._lock:
            if not self._recording:
                return
            if self._total < self._max_samples:
                self._frames.append(block)
                self._total += len(block)
            # fast attack, slow decay for a pleasant meter
            self._level = max(rms, self._level * 0.82)
            if rms > 0.012:
                self._last_voice = time.monotonic()

    def stop(self) -> np.ndarray:
        self._recording = False
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        with self._lock:
            frames, self._frames = self._frames, []
        if not frames:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(frames).astype(np.float32, copy=False)

    def cancel(self) -> None:
        self._recording = False
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        with self._lock:
            self._frames = []

    # -- state ------------------------------------------------------------
    @property
    def is_recording(self) -> bool:
        return self._recording

    @property
    def level(self) -> float:
        return self._level

    @property
    def seconds(self) -> float:
        return self._total / self.sample_rate if self.sample_rate else 0.0

    def silence_seconds(self) -> float:
        return time.monotonic() - self._last_voice

    def snapshot_from(self, index: int) -> tuple[np.ndarray, int]:
        """Return samples appended since *index* (for incremental streaming)."""
        with self._lock:
            frames = self._frames
            total = 0
            out = []
            for f in frames:
                if total + len(f) <= index:
                    total += len(f)
                    continue
                start = max(0, index - total)
                out.append(f[start:])
                index = total + len(f)
        if not out:
            return np.zeros(0, dtype=np.float32), 0
        return np.concatenate(out).astype(np.float32, copy=False), sum(len(x) for x in out)


def _resample(x: np.ndarray, src: int, dst: int) -> np.ndarray:
    if src == dst or len(x) == 0:
        return x
    n = int(round(len(x) * dst / src))
    if n <= 1:
        return x[:1]
    xi = np.linspace(0, len(x) - 1, n)
    return np.interp(xi, np.arange(len(x)), x).astype(np.float32)


def input_devices() -> list[tuple[int, str]]:
    out = []
    try:
        for i, d in enumerate(sd.query_devices()):
            if d.get("max_input_channels", 0) > 0:
                out.append((i, d.get("name", f"device {i}")))
    except Exception:
        pass
    return out


def trim_silence(pcm: np.ndarray, sr: int = 16000, pad_ms: int = 120) -> np.ndarray:
    """Cheap energy trim so short utterances don't pay for trailing silence."""
    if len(pcm) < sr // 5:
        return pcm
    frame = int(sr * 0.02)
    n = len(pcm) // frame
    if n == 0:
        return pcm
    rms = np.sqrt(np.mean(pcm[: n * frame].reshape(n, frame) ** 2, axis=1) + 1e-12)
    voice = np.where(rms > 0.008)[0]
    if len(voice) == 0:
        return pcm
    pad = int(pad_ms / 1000 * sr / frame)
    a = max(0, voice[0] - pad) * frame
    b = min(n, voice[-1] + pad + 1) * frame
    return pcm[a:b]
