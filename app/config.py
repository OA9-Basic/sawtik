"""Application configuration and paths."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

APP_NAME = "Sawtik"
ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = ROOT / "models"
DATA_DIR = ROOT / "data"
VOICES_DIR = ROOT / "voices"
TOOLS_DIR = ROOT / "tools"
CONFIG_PATH = DATA_DIR / "settings.json"
HISTORY_PATH = DATA_DIR / "history.jsonl"


@dataclass
class Settings:
    hotkey: str = "ctrl+alt+d"
    hold_ms: int = 320
    language: str = "auto"            # auto | ar | en | mixed
    engine: str = "cohere"            # cohere | nemotron | whisper
    backend: str = "cpu"              # cpu | vulkan | auto
    threads: int = 0                  # 0 = auto (all physical cores)
    auto_paste: bool = True
    keep_clipboard: bool = True
    auto_stop_silence: bool = True
    silence_ms: int = 1400
    min_record_ms: int = 250
    max_record_s: int = 180
    play_beep: bool = True
    tts_engine: str = "egyptian"      # egyptian | chatterbox | piper | none
    tts_voice_ar: str = "ar_JO-kareem-medium"
    tts_voice_en: str = "en_US-lessac-medium"
    tts_speed: float = 1.2            # playback tempo (pitch preserved)
    tts_pitch: float = 2.0            # semitones; the default voice is very deep
    tts_speaker_wav: str = ""
    tts_speaker_text: str = ""
    #: English voice description put in front of the text (VoxCPM2 voice design),
    #: e.g. "A young Egyptian man, friendly and natural"
    tts_voice_desc: str = ""
    tts_prewarm: bool = True          # load the voice model after startup (idle)
    ui_lang: str = "ar"
    overlay: bool = True
    history_limit: int = 300
    input_device: int | None = None
    sample_rate: int = 16000
    onboarding_done: bool = False
    config_version: int = 4


def ensure_dirs() -> None:
    for d in (MODELS_DIR, DATA_DIR, VOICES_DIR, TOOLS_DIR):
        d.mkdir(parents=True, exist_ok=True)


def load_settings() -> Settings:
    ensure_dirs()
    if CONFIG_PATH.exists():
        try:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            raw = {}
        known = {f.name for f in fields(Settings)}
        s = Settings(**{k: v for k, v in raw.items() if k in known})
        if int(raw.get("config_version", 0) or 0) < 2:
            # v1 -> v2: right ctrl fires on every Ctrl press; Piper Arabic sounded poor
            if s.hotkey in ("right ctrl", ""):
                s.hotkey = "ctrl+alt+d"
            if s.tts_engine in ("piper", ""):
                s.tts_engine = "chatterbox"
            s.config_version = 2
        if int(raw.get("config_version", 0) or 0) < 3:
            # v2 -> v3: Chatterbox Arabic is weak, the Egyptian VoxCPM2 fine-tune
            # sounds native; move anyone who did not pick "none" explicitly
            if s.tts_engine in ("chatterbox", "piper", ""):
                s.tts_engine = "egyptian"
            s.config_version = 3
        if int(raw.get("config_version", 0) or 0) < 4:
            # v3 -> v4: the VoxCPM2 default voice is very deep and slow — speed
            # it up and lift the pitch unless the user already tuned those knobs
            if float(raw.get("tts_speed", 1.0) or 1.0) == 1.0:
                s.tts_speed = 1.2
            if "tts_pitch" not in raw:
                s.tts_pitch = 2.0
            s.config_version = 4
        if s.config_version != raw.get("config_version"):
            save_settings(s)
        return s
    return Settings()


def save_settings(s: Settings) -> None:
    ensure_dirs()
    tmp = CONFIG_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(s), ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, CONFIG_PATH)


# --- model registry -------------------------------------------------------

@dataclass(frozen=True)
class ModelSpec:
    key: str
    filename: str
    repo: str
    role: str            # final | stream | langid | vad | tts
    size_mb: int
    label: str
    languages: tuple[str, ...] = ()
    default: bool = False


MODEL_SPECS: tuple[ModelSpec, ...] = (
    ModelSpec(
        key="cohere",
        filename="cohere-transcribe-arabic-07-2026-Q5_K_M.gguf",
        repo="handy-computer/cohere-transcribe-arabic-07-2026-gguf",
        role="final",
        size_mb=1770,
        label="Cohere Arabic — أعلى دقة للعربي والخلط مع الإنجليزي",
        languages=("ar", "en"),
        default=True,
    ),
    ModelSpec(
        key="nemotron",
        filename="nemotron-3.5-asr-streaming-0.6b-Q8_0.gguf",
        repo="handy-computer/nemotron-3.5-asr-streaming-0.6b-gguf",
        role="stream",
        size_mb=751,
        label="Nemotron 3.5 Streaming — كتابة لحظية أثناء الكلام",
        default=True,
    ),
    ModelSpec(
        key="whisper",
        filename="whisper-large-v3-turbo-Q5_K_M.gguf",
        repo="handy-computer/whisper-large-v3-turbo-gguf",
        role="final",
        size_mb=620,
        label="Whisper large-v3-turbo — احتياطي، 100 لغة",
    ),
    ModelSpec(
        key="egyptian_tts",
        filename="egyptian-arabic-tts-Q8_0.gguf",
        repo="rassmos/egyptian-arabic-tts-GGUF",
        role="tts",
        size_mb=1497,
        label="صوت مصري طبيعي (VoxCPM2) — المحرك الأساسي للصوت",
    ),
    ModelSpec(
        key="egyptian_tts_mmproj",
        filename="mmproj-egyptian-arabic-tts-BF16.gguf",
        repo="rassmos/egyptian-arabic-tts-GGUF",
        role="tts",
        size_mb=1920,
        label="صوت مصري — ملف الصوت المساعد (mmproj)",
    ),
    ModelSpec(
        key="chatterbox",
        filename="chatterbox-Q8_0.gguf",
        repo="ggml-org/chatterbox-GGUF",
        role="tts",
        size_mb=559,
        label="Chatterbox TTS — إنجليزي ممتاز",
    ),
    ModelSpec(
        key="chatterbox_mmproj",
        filename="mmproj-chatterbox-F16.gguf",
        repo="ggml-org/chatterbox-GGUF",
        role="tts",
        size_mb=595,
        label="Chatterbox — ملف الصوت المساعد (mmproj)",
    ),
    ModelSpec(
        key="langid",
        filename="lang-id-voxlingua107-ecapa-Q8_0.gguf",
        repo="handy-computer/lang-id-voxlingua107-ecapa-gguf",
        role="langid",
        size_mb=27,
        label="كشف اللغة",
        default=True,
    ),
    ModelSpec(
        key="vad",
        filename="silero-vad-v6.2-F32.gguf",
        repo="handy-computer/silero-vad-v6.2-gguf",
        role="vad",
        size_mb=2,
        label="كشف الكلام / السكوت",
        default=True,
    ),
)

BY_KEY = {m.key: m for m in MODEL_SPECS}


def model_path(spec: ModelSpec) -> Path:
    return MODELS_DIR / spec.filename


def installed(spec: ModelSpec) -> bool:
    p = model_path(spec)
    return p.exists() and p.stat().st_size > 1024 * 1024
