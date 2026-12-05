"""Text-to-speech engines.

Engines, all offline:
  * egyptian  — Trelis Egyptian-Arabic (VoxCPM2) fine-tune, GGUF, run by a
                persistent llama-server. Natural Cairene accent, voice design
                ("(A young Egyptian man, ...)text") and voice cloning.
  * chatterbox— Chatterbox Multilingual V3 (GGUF). Best English, decent Arabic.
  * piper     — legacy, no longer offered in the UI (its build crashes here).

Models and the llama.cpp binaries are downloaded from Settings -> الصوت.
"""
from __future__ import annotations

import base64
import json
import os
import re
import socket
import subprocess
import threading
import time
import urllib.request
import wave
from pathlib import Path

from .config import MODELS_DIR, TOOLS_DIR, VOICES_DIR

# -- llama.cpp based engines -------------------------------------------------
LLAMA_ZIP_URL = (
    "https://github.com/ggml-org/llama.cpp/releases/download/b12969/"
    "llama-b12969-bin-win-cpu-x64.zip"
)

CHATTERBOX_REPO = "ggml-org/chatterbox-GGUF"
CHATTERBOX_BACKBONE = "chatterbox-Q8_0.gguf"
CHATTERBOX_MMPROJ = "mmproj-chatterbox-F16.gguf"

EGYPTIAN_REPO = "rassmos/egyptian-arabic-tts-GGUF"
EGYPTIAN_BACKBONE = "egyptian-arabic-tts-Q8_0.gguf"
EGYPTIAN_MMPROJ = "mmproj-egyptian-arabic-tts-BF16.gguf"

# -- Piper ------------------------------------------------------------------
PIPER_URL = "https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_windows_amd64.zip"
VOICE_REPO = "rhasspy/piper-voices"

_AR = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")
_LAT = re.compile(r"[A-Za-z0-9]")
_SENTENCE = re.compile(r"(?<=[.!?؟،,;؛:])\s+")


def llama_tts_exe() -> Path:
    return TOOLS_DIR / "llama" / "llama-tts.exe"


def llama_server_exe() -> Path:
    return TOOLS_DIR / "llama" / "llama-server.exe"


def piper_exe() -> Path:
    return TOOLS_DIR / "piper" / "piper.exe"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _log(msg: str) -> None:
    try:
        from .config import DATA_DIR

        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(DATA_DIR / "tts.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")
    except Exception:
        pass


def _pid_file() -> Path:
    from .config import DATA_DIR

    return DATA_DIR / "tts_servers.json"


def _remember_pid(pid: int) -> None:
    try:
        p = _pid_file()
        p.parent.mkdir(parents=True, exist_ok=True)
        pids = set()
        if p.exists():
            pids = set(json.loads(p.read_text() or "[]"))
        pids.add(pid)
        p.write_text(json.dumps(sorted(pids)))
    except Exception:
        pass


def _forget_pid(pid: int) -> None:
    try:
        p = _pid_file()
        pids = set(json.loads(p.read_text() or "[]")) if p.exists() else set()
        pids.discard(pid)
        p.write_text(json.dumps(sorted(pids)))
    except Exception:
        pass


def cleanup_stale_servers() -> None:
    """Kill llama-server processes left behind by a previous (crashed) run."""
    try:
        import psutil

        p = _pid_file()
        if not p.exists():
            return
        for pid in json.loads(p.read_text() or "[]"):
            try:
                proc = psutil.Process(int(pid))
                if "llama-server" in proc.name().lower():
                    proc.kill()
            except Exception:
                pass
        p.unlink(missing_ok=True)
    except Exception:
        pass


class _Server:
    """Persistent llama-server process.

    One llama-tts CLI call per sentence re-reads 1-3 GB of GGUF from disk: on a
    slow disk that is 30-50 s per sentence. A local server loads the model once
    and answers in ~2-5 s, so it is the default path and the CLI is the fallback.
    """

    def __init__(self, backbone: str, mmproj: str, threads: int):
        self.backbone = backbone
        self.mmproj = mmproj
        self.threads = threads
        self.port = 0
        self.proc: subprocess.Popen | None = None
        self.dead = False
        self._lock = threading.Lock()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def ensure(self, timeout_s: float = 180.0) -> bool:
        with self._lock:
            if self.proc is not None and self.proc.poll() is None:
                return True
            if self.dead:
                return False
            exe = llama_server_exe()
            if not exe.exists():
                _log(f"server exe missing: {exe}")
                self.dead = True
                return False
            self.port = _free_port()
            cmd = [
                str(exe),
                "-m", str(MODELS_DIR / self.backbone),
                "-mm", str(MODELS_DIR / self.mmproj),
                "-c", "2048",
                "-t", str(self.threads),
                "--host", "127.0.0.1",
                "--port", str(self.port),
            ]
            try:
                self.proc = subprocess.Popen(
                    cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except Exception as e:  # noqa: BLE001
                _log(f"server start failed: {e}")
                self.dead = True
                return False
            if self.proc is not None:
                _remember_pid(self.proc.pid)
            deadline = time.monotonic() + timeout_s
            while time.monotonic() < deadline:
                if self.proc.poll() is not None:
                    _log("server died during load")
                    self.dead = True
                    self.proc = None
                    return False
                try:
                    with urllib.request.urlopen(self.url + "/health", timeout=2) as r:
                        if r.status == 200:
                            return True
                except Exception:
                    time.sleep(0.5)
            self.stop()
            self.dead = True
            return False

    def synth(self, prompt: str, lang: str | None, out: Path,
              speaker_b64: str = "") -> bool:
        if not self.ensure():
            return False
        payload: dict = {"input": prompt, "response_format": "wav", "seed": -1}
        if lang:
            payload["lang"] = lang
        if speaker_b64:
            payload["speaker_ref_b64"] = speaker_b64
        req = urllib.request.Request(
            self.url + "/v1/audio/speech",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                data = r.read()
        except Exception:
            return False
        if len(data) < 1000 or not data.startswith(b"RIFF"):
            return False
        out.write_bytes(data)
        return True

    def stop(self) -> None:
        with self._lock:
            proc, self.proc = self.proc, None
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=5)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            if proc is not None:
                _forget_pid(proc.pid)


_SERVERS: dict[str, _Server] = {}


def _server_for(backbone: str, mmproj: str, threads: int) -> _Server:
    key = f"{backbone}|{mmproj}|{threads}"
    srv = _SERVERS.get(key)
    if srv is None:
        srv = _Server(backbone, mmproj, threads)
        _SERVERS[key] = srv
    return srv


def shutdown_servers() -> None:
    for srv in list(_SERVERS.values()):
        srv.stop()
    _SERVERS.clear()
    try:
        _pid_file().unlink(missing_ok=True)
    except Exception:
        pass


def prewarm(settings) -> None:
    """Load the TTS model in the background so the first "اسمع" is instant."""
    if getattr(settings, "tts_engine", "none") in ("none", ""):
        return
    engine = make(settings)
    if not isinstance(engine, LlamaTTS):
        return
    if not type(engine).ready()[0]:
        return

    def job() -> None:
        _server_for(engine.backbone, engine.mmproj, engine.threads).ensure()

    threading.Thread(target=job, daemon=True, name="tts-prewarm").start()


# -- text splitting ---------------------------------------------------------
def split_by_script(text: str) -> list[tuple[str, str]]:
    """Split into ('ar'|'en', chunk) runs, keeping punctuation with neighbours."""
    out: list[tuple[str, str]] = []
    cur: list[str] = []
    cur_lang = "neutral"
    for ch in text:
        if _AR.search(ch):
            lang = "ar"
        elif _LAT.search(ch):
            lang = "en"
        else:
            cur.append(ch)
            continue
        if cur_lang not in ("neutral", lang) and "".join(cur).strip():
            out.append((cur_lang, "".join(cur)))
            cur = []
        cur_lang = lang
        cur.append(ch)
    if "".join(cur).strip():
        out.append((cur_lang if cur_lang != "neutral" else "en", "".join(cur)))
    return out


def split_chunks(text: str, max_len: int = 220) -> list[tuple[str, str]]:
    """Script split + sentence split so each TTS call stays short and stable."""
    chunks: list[tuple[str, str]] = []
    for lang, part in split_by_script(text):
        part = part.strip()
        if not part:
            continue
        if len(part) <= max_len:
            chunks.append((lang, part))
            continue
        buf = ""
        for sentence in _SENTENCE.split(part):
            if not sentence:
                continue
            if len(buf) + len(sentence) + 1 <= max_len:
                buf = f"{buf} {sentence}".strip()
            else:
                if buf:
                    chunks.append((lang, buf))
                while len(sentence) > max_len:
                    chunks.append((lang, sentence[:max_len]))
                    sentence = sentence[max_len:]
                buf = sentence
        if buf:
            chunks.append((lang, buf))
    return chunks


def _concat_wavs(paths: list[Path], out: Path) -> None:
    params = None
    frames: list[bytes] = []
    for p in paths:
        try:
            with wave.open(str(p), "rb") as w:
                params = w.getparams()
                frames.append(w.readframes(w.getnframes()))
        except Exception:
            continue
    if not params:
        return
    with wave.open(str(out), "wb") as w:
        w.setparams(params)
        for f in frames:
            w.writeframes(f)


def _play(path: Path) -> None:
    try:
        import winsound

        winsound.PlaySound(str(path), winsound.SND_FILENAME)
    except Exception:
        pass


def ffmpeg_exe() -> str | None:
    """ffmpeg from PATH or bundled under tools/ffmpeg."""
    import shutil

    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    for name in ("ffmpeg.exe", "ffmpeg"):
        p = TOOLS_DIR / "ffmpeg" / name
        if p.exists():
            return str(p)
    return None


def make_faster(src: Path, dst: Path, speed: float = 1.0, pitch: float = 0.0) -> bool:
    """Speed up / raise pitch in place-ish.

    speed  1.0 = unchanged, 1.25 = 25 % faster, pitch stays the same.
    pitch  semitones; +2 makes a very deep voice sound normal-human.

    Uses ffmpeg (asetrate + atempo) when available, otherwise a plain resample
    which couples pitch and speed.
    """
    if abs(speed - 1.0) < 0.01 and abs(pitch) < 0.01:
        return False
    try:
        import numpy as np
        import soundfile as sf

        data, sr = sf.read(src, dtype="float32", always_2d=False)
    except Exception:
        return False
    if data.size == 0:
        return False
    p = 2.0 ** (pitch / 12.0)
    ff = ffmpeg_exe()
    if ff:
        tempo = max(0.5, min(2.0, speed / p))
        filt = f"asetrate={sr}*{p},aresample={sr},atempo={tempo}"
        cmd = [ff, "-y", "-loglevel", "error", "-i", str(src), "-filter:a", filt,
               "-ar", str(sr), str(dst)]
        try:
            subprocess.run(cmd, timeout=120, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            return False
        return dst.exists() and dst.stat().st_size > 44
    # fallback: resample (pitch moves with speed, still fixes "too deep/slow")
    n = max(1, int(len(data) / max(0.5, speed * p)))
    idx = np.linspace(0, len(data) - 1, n)
    out = np.interp(idx, np.arange(len(data)), data).astype("float32")
    sf.write(dst, out, sr)
    return True


_warm = False


def is_warm() -> bool:
    """True once a synthesis finished: the GGUF pages are hot in RAM."""
    return _warm


# -- llama.cpp TTS engines ---------------------------------------------------
class LlamaTTS:
    """Shared driver for the GGUFs that llama-tts can run."""

    backbone = ""
    mmproj = ""
    repo = ""
    #: language hints the model accepts; None = ignore hint entirely
    lang_hints: tuple[str, ...] = ("ar", "en")
    #: VoxCPM2 reads a voice description in parentheses before the text
    supports_voice_desc = False

    def __init__(self, threads: int = 12, speaker_wav: str = "", speaker_text: str = "",
                 speed: float = 1.0, pitch: float = 0.0, voice_desc: str = ""):
        self.threads = threads
        self.speaker_wav = speaker_wav
        self.speaker_text = speaker_text
        self.speed = speed
        self.pitch = pitch
        self.voice_desc = voice_desc
        self._lock = threading.Lock()

    # -- availability ------------------------------------------------------
    @classmethod
    def ready(cls) -> tuple[bool, str]:
        if not llama_tts_exe().exists() and not llama_server_exe().exists():
            return False, "محرك llama-tts مش متحمّل"
        for f in (cls.backbone, cls.mmproj):
            if not (MODELS_DIR / f).exists():
                return False, f"مودل الصوت ناقص: {f}"
        return True, ""

    # -- speaking ----------------------------------------------------------
    def speak(self, text: str) -> None:
        if text.strip():
            threading.Thread(target=self._speak_blocking, args=(text,), daemon=True,
                             name="tts").start()

    def _speak_blocking(self, text: str) -> None:
        with self._lock:
            chunks = split_chunks(text)
            if not chunks:
                return
            tmp_dir = VOICES_DIR / "_tts"
            tmp_dir.mkdir(parents=True, exist_ok=True)
            outs: list[Path] = [tmp_dir / f"tts_{os.getpid()}_{i}.wav" for i in range(len(chunks))]
            finished = threading.Event()
            cancelled = threading.Event()

            def play_all() -> None:
                # Play chunk i while chunk i+1 is still synthesizing: the first
                # sentence starts as soon as it exists instead of after the lot.
                for out in outs:
                    while not cancelled.is_set():
                        if out.exists() and out.stat().st_size > 44:
                            _play(out)
                            break
                        if finished.is_set():
                            return  # synthesis ended and this chunk never came
                        time.sleep(0.1)

            player = threading.Thread(target=play_all, daemon=True, name="tts-play")
            player.start()
            try:
                for (lang, chunk), out in zip(chunks, outs):
                    self._synth(chunk, lang, out)
            finally:
                finished.set()
                player.join(timeout=180)
                cancelled.set()
                for p in outs:
                    p.unlink(missing_ok=True)

    def _speaker_b64(self) -> str:
        p = Path(self.speaker_wav) if self.speaker_wav else None
        if not p or not p.exists():
            return ""
        try:
            return base64.b64encode(p.read_bytes()).decode("ascii")
        except Exception:
            return ""

    def _synth_cli(self, prompt: str, lang: str | None, raw: Path) -> bool:
        cmd = [
            str(llama_tts_exe()),
            "-m", str(MODELS_DIR / self.backbone),
            "-mm", str(MODELS_DIR / self.mmproj),
            "-p", prompt,
            "-o", str(raw),
            "-t", str(self.threads),
            # the default ctx is too large for a CPU-only box and the kv-cache
            # allocation fails; 2048 tokens is plenty for one sentence
            "-c", "2048",
        ]
        if lang:
            cmd += ["--tts-lang", lang]
        if self.speaker_wav and Path(self.speaker_wav).exists():
            cmd += ["--tts-speaker-file", self.speaker_wav]
            if self.speaker_text:
                cmd += ["--tts-speaker-text", self.speaker_text]
        try:
            subprocess.run(cmd, timeout=600, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            return False
        return raw.exists() and raw.stat().st_size > 44

    def _synth(self, text: str, lang: str, out: Path) -> bool:
        raw = out.with_name(out.stem + ".raw.wav")
        prompt = text
        if self.supports_voice_desc and self.voice_desc.strip():
            prompt = f"({self.voice_desc.strip()}){text}"
        lang_hint = lang if lang in self.lang_hints else None
        # persistent server first (loads the model once, ~2-5 s per sentence);
        # the one-shot CLI re-reads gigabytes from disk and is only a fallback
        srv = _server_for(self.backbone, self.mmproj, self.threads)
        ok = srv.synth(prompt, lang_hint, raw, self._speaker_b64())
        if not ok:
            ok = self._synth_cli(prompt, lang_hint, raw)
        if ok:
            global _warm
            _warm = True
            if not make_faster(raw, out, self.speed, self.pitch):
                try:
                    os.replace(raw, out)
                except OSError:
                    pass
        raw.unlink(missing_ok=True)
        return ok and out.exists() and out.stat().st_size > 44


class EgyptianTTS(LlamaTTS):
    """Cairene Egyptian Arabic (Trelis fine-tune of VoxCPM2). Arabic only."""

    backbone = EGYPTIAN_BACKBONE
    mmproj = EGYPTIAN_MMPROJ
    repo = EGYPTIAN_REPO
    lang_hints = ()  # model is Arabic-only, it rejects --tts-lang
    supports_voice_desc = True

    def _synth(self, text: str, lang: str, out: Path) -> bool:
        if lang == "en" and not _AR.search(text) and ChatterboxTTS.ready()[0]:
            # English through the Egyptian voice would come out heavily accented;
            # use Chatterbox when it is installed, otherwise fall back to the
            # Egyptian model (accented English beats silence).
            return ChatterboxTTS(self.threads, self.speaker_wav,
                                 self.speaker_text, speed=self.speed,
                                 pitch=self.pitch)._synth(text, "en", out)
        return super()._synth(text, lang, out)


class ChatterboxTTS(LlamaTTS):
    backbone = CHATTERBOX_BACKBONE
    mmproj = CHATTERBOX_MMPROJ
    repo = CHATTERBOX_REPO
    lang_hints = ("ar", "en")


# -- Piper engine ------------------------------------------------------------
def voice_paths(name: str) -> tuple[Path, Path]:
    lang = name.split("-")[0]
    return VOICES_DIR / lang / f"{name}.onnx", VOICES_DIR / lang / f"{name}.onnx.json"


def voice_urls(name: str) -> tuple[str, str]:
    lang = name.split("-")[0]
    family = lang.split("_")[0]
    speaker = name.split("-")[1]
    quality = "-".join(name.split("-")[2:])
    stem = f"{family}/{lang}/{speaker}/{quality}/{name}"
    return (
        f"https://huggingface.co/{VOICE_REPO}/resolve/main/{stem}.onnx",
        f"https://huggingface.co/{VOICE_REPO}/resolve/main/{stem}.onnx.json",
    )


class PiperTTS:
    def __init__(self, voice_ar: str, voice_en: str, speed: float = 1.0):
        self.voice_ar = voice_ar
        self.voice_en = voice_en
        self.speed = speed
        self._lock = threading.Lock()

    @staticmethod
    def ready(voice_ar: str, voice_en: str) -> tuple[bool, str]:
        if not piper_exe().exists():
            return False, "محرك Piper مش متحمّل"
        for name in (voice_ar, voice_en):
            a, b = voice_paths(name)
            if not a.exists() or not b.exists():
                return False, f"الصوت {name} مش متحمّل"
        return True, ""

    def speak(self, text: str) -> None:
        if text.strip():
            threading.Thread(target=self._speak_blocking, args=(text,), daemon=True).start()

    def _speak_blocking(self, text: str) -> None:
        with self._lock:
            parts = split_chunks(text)
            wavs: list[Path] = []
            for i, (lang, chunk) in enumerate(parts):
                name = self.voice_ar if lang == "ar" else self.voice_en
                model, cfg = voice_paths(name)
                if not model.exists():
                    continue
                out = VOICES_DIR / f"_piper_{os.getpid()}_{i}.wav"
                self._synth(chunk, model, cfg, out)
                if out.exists() and out.stat().st_size > 44:
                    wavs.append(out)
            if not wavs:
                return
            merged = VOICES_DIR / f"_piper_{os.getpid()}_all.wav"
            _concat_wavs(wavs, merged)
            for w in wavs:
                w.unlink(missing_ok=True)
            _play(merged)

    def _synth(self, text: str, model: Path, cfg: Path, out: Path) -> None:
        cmd = [
            str(piper_exe()),
            "--model", str(model),
            "--config", str(cfg),
            "--output_file", str(out),
            "--length_scale", str(1.0 / max(0.3, self.speed)),
        ]
        try:
            subprocess.run(cmd, input=text.encode("utf-8"), timeout=120,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            pass


# -- engines -----------------------------------------------------------------
ENGINES = {
    "egyptian": (EgyptianTTS, "مصري طبيعي (VoxCPM2)"),
    "chatterbox": (ChatterboxTTS, "Chatterbox — إنجليزي ممتاز"),
    "none": (None, "بدون"),
}


def make(settings, engine: str | None = None) -> "LlamaTTS | PiperTTS | None":
    """Build the configured TTS engine (None when disabled)."""
    engine = engine or getattr(settings, "tts_engine", "egyptian")
    if engine == "piper":  # old installs: Piper Arabic sounded bad and its build crashes
        engine = "egyptian"
    threads = getattr(settings, "threads", 0) or 12
    speaker_wav = getattr(settings, "tts_speaker_wav", "")
    speaker_text = getattr(settings, "tts_speaker_text", "")
    if engine in ("egyptian", "chatterbox"):
        cls = ENGINES[engine][0]
        return cls(threads=max(4, min(16, threads)), speaker_wav=speaker_wav,
                   speaker_text=speaker_text,
                   speed=float(getattr(settings, "tts_speed", 1.2) or 1.2),
                   pitch=float(getattr(settings, "tts_pitch", 0.0) or 0.0),
                   voice_desc=getattr(settings, "tts_voice_desc", ""))
    if engine == "piper":
        return PiperTTS(settings.tts_voice_ar, settings.tts_voice_en, settings.tts_speed)
    return None


# -- installers --------------------------------------------------------------
def install_llama_tts(progress=None) -> None:
    import zipfile

    from .downloader import download_bytes

    zip_path = TOOLS_DIR / "llama.zip"
    download_bytes(LLAMA_ZIP_URL, zip_path, progress)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(TOOLS_DIR / "llama")
    zip_path.unlink(missing_ok=True)


def install_chatterbox(progress=None) -> None:
    from .downloader import download_file

    download_file(CHATTERBOX_REPO, CHATTERBOX_BACKBONE, MODELS_DIR, progress)
    download_file(CHATTERBOX_REPO, CHATTERBOX_MMPROJ, MODELS_DIR, progress)


def install_egyptian(progress=None) -> None:
    from .downloader import download_file

    download_file(EGYPTIAN_REPO, EGYPTIAN_BACKBONE, MODELS_DIR, progress)
    download_file(EGYPTIAN_REPO, EGYPTIAN_MMPROJ, MODELS_DIR, progress)


def install_piper(progress=None) -> None:
    import zipfile

    from .downloader import download_bytes

    zip_path = TOOLS_DIR / "piper.zip"
    download_bytes(PIPER_URL, zip_path, progress)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(TOOLS_DIR)
    zip_path.unlink(missing_ok=True)


def install_voice(name: str, progress=None) -> None:
    from .downloader import download_bytes

    model_url, cfg_url = voice_urls(name)
    model, cfg = voice_paths(name)
    model.parent.mkdir(parents=True, exist_ok=True)
    download_bytes(model_url, model, progress)
    download_bytes(cfg_url, cfg, progress)
