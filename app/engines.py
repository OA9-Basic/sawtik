"""ASR engine wrapper around transcribe.cpp (GGUF models).

Rules that keep the UI responsive:
- model loading never happens while the global lock is held, and never on the
  GUI thread (callers that must stay non-blocking use `open_stream`/`ready`);
- each model has its own lock, so Cohere loading does not block Nemotron;
- inference releases the GIL inside the native library, so worker threads are safe.
"""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass

import numpy as np

from . import config
from .config import BY_KEY, Settings, installed, model_path


@dataclass
class AsrResult:
    text: str
    language: str
    seconds: float
    rtf: float


class StreamHandle:
    """Thin wrapper keeping the native stream + feed bookkeeping together."""

    def __init__(self, stream, language: str | None):
        self.stream = stream
        self.language = language
        self.fed = 0
        self._text = ""

    def feed(self, pcm: np.ndarray) -> str:
        if len(pcm):
            self.stream.feed(pcm)
            self.fed += len(pcm)
        return self.text()

    def text(self) -> str:
        try:
            self._text = self.stream.text().display
        except Exception:
            pass
        return self._text

    def close(self) -> None:
        try:
            self.stream.reset()
        except Exception:
            pass


class Engine:
    """Loads models lazily with per-model locks."""

    def __init__(self, settings: Settings):
        self.s = settings
        self._models: dict[str, object] = {}
        self._sessions: dict[str, object] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._loading: dict[str, threading.Event] = {}
        self._lock = threading.RLock()
        self._backend = settings.backend if settings.backend != "auto" else "auto"

    # -- thread config -----------------------------------------------------
    @property
    def n_threads(self) -> int:
        if self.s.threads and self.s.threads > 0:
            return self.s.threads
        # leave headroom so Windows stays smooth while transcribing
        return max(4, min(16, (os.cpu_count() or 8) // 2 - 2))

    def _lock_for(self, key: str) -> threading.Lock:
        with self._lock:
            return self._locks.setdefault(key, threading.Lock())

    # -- loading ----------------------------------------------------------
    def _load(self, key: str):
        with self._lock:
            model = self._models.get(key)
            if model is not None:
                return model
            waiter = self._loading.get(key)
        if waiter is not None:
            waiter.wait(90)
            with self._lock:
                model = self._models.get(key)
            if model is not None:
                return model
            raise RuntimeError(f"model {key} failed to load")
        with self._lock:
            self._loading[key] = threading.Event()
            waiter = self._loading[key]
        try:
            spec = BY_KEY[key]
            if not installed(spec):
                raise FileNotFoundError(f"model missing: {spec.filename}")
            import transcribe_cpp as tc
            model = tc.Model(str(model_path(spec)), backend=self._backend)
            with self._lock:
                self._models[key] = model
            return model
        finally:
            waiter.set()
            with self._lock:
                self._loading.pop(key, None)

    def _session(self, key: str):
        with self._lock:
            sess = self._sessions.get(key)
        if sess is not None:
            return sess
        with self._lock_for(key):
            with self._lock:
                sess = self._sessions.get(key)
            if sess is not None:
                return sess
            model = self._load(key)
            role = BY_KEY[key].role
            if role == "langid":
                sess = model.langid_session(n_threads=self.n_threads)
            elif role == "vad":
                sess = model.vad_session(n_threads=self.n_threads)
            else:
                sess = model.session(n_threads=self.n_threads)
            with self._lock:
                self._sessions[key] = sess
            return sess

    def ready(self, key: str) -> bool:
        with self._lock:
            return key in self._sessions

    def available(self, key: str) -> bool:
        return installed(BY_KEY[key])

    def preload(self, keys: list[str]) -> None:
        for k in keys:
            if k not in BY_KEY:
                continue
            try:
                self._load(k)
                if BY_KEY[k].role in ("final", "stream"):
                    self._session(k)
            except Exception:
                pass

    def warmup(self) -> None:
        """Load the streaming model first (fast), then the final engine."""
        order = ["nemotron", "langid", "vad", self.s.engine]
        for key in dict.fromkeys(order):
            if key not in BY_KEY or not self.available(key):
                continue
            try:
                self._session(key)
            except Exception:
                pass
        if self.available("cohere") and self.s.engine == "cohere":
            try:
                self._session("cohere")
            except Exception:
                pass

    # -- helpers ----------------------------------------------------------
    def _supports(self, key: str, lang: str | None) -> str | None:
        if not lang:
            return None
        try:
            caps = self._load(key).capabilities
            langs = list(caps.languages or ())
            if lang in langs:
                return lang
            for code in langs:
                if code.lower().startswith(lang.lower() + "-"):
                    return code
            return None
        except Exception:
            return None

    def detect_language(self, pcm: np.ndarray, allowed: list[str] | None = None) -> str | None:
        if not self.available("langid"):
            return None
        try:
            sess = self._session("langid")
            res = sess.run(pcm, allowed=allowed)
            if res.candidates:
                return res.candidates[0].code
        except Exception:
            return None
        return None

    def resolve_language(self, pcm: np.ndarray, mode: str) -> str | None:
        if mode in ("ar", "en"):
            return mode
        top = self.detect_language(pcm, allowed=["ar", "en"] if mode == "mixed" else None)
        if mode == "mixed":
            return top or "ar"
        if top in ("ar", "en"):
            return top
        return None

    # -- inference --------------------------------------------------------
    def transcribe(self, pcm: np.ndarray, language: str | None, key: str | None = None) -> AsrResult:
        key = key or self.s.engine
        if not self.available(key):
            for fallback in ("cohere", "whisper", "nemotron"):
                if self.available(fallback):
                    key = fallback
                    break
            else:
                raise FileNotFoundError("No ASR model installed")
        sess = self._session(key)
        hint = self._supports(key, language)
        t0 = time.perf_counter()
        res = sess.run(pcm, language=hint) if hint else sess.run(pcm)
        el = time.perf_counter() - t0
        dur = len(pcm) / 16000.0
        return AsrResult(text=res.text, language=res.language or (hint or ""), seconds=el, rtf=dur / el if el else 0.0)

    def open_stream(self, language: str | None) -> StreamHandle | None:
        """Non-blocking: returns None unless the streaming model is already loaded."""
        if "nemotron" not in self._sessions:
            return None
        try:
            sess = self._session("nemotron")
            hint = self._supports("nemotron", language)
            stream = sess.stream(language=hint) if hint else sess.stream()
            return StreamHandle(stream, hint)
        except Exception:
            return None

    def vad_segments(self, pcm: np.ndarray) -> list[tuple[float, float]]:
        if not self.available("vad"):
            return []
        try:
            res = self._session("vad").run(pcm)
            return [(s.t0_ms / 1000, s.t1_ms / 1000) for s in res.segments]
        except Exception:
            return []

    def close(self) -> None:
        with self._lock:
            sessions = list(self._sessions.values())
            models = list(self._models.values())
            self._sessions.clear()
            self._models.clear()
        for sess in sessions:
            try:
                sess.close()
            except Exception:
                pass
        for model in models:
            try:
                model.close()
            except Exception:
                pass
