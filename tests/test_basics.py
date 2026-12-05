import numpy as np
import pytest

from app import textproc
from app.audio import _resample, trim_silence
from app.tts import split_by_script


def test_clean_collapses_spaces():
    assert textproc.clean("  أهلاً   بيك  ") == "أهلاً بيك"


def test_clean_punctuation_spacing():
    assert textproc.clean("hello , world .") == "hello, world."
    assert textproc.clean("ازيك ؟ عامل ايه ؟") == "ازيك؟ عامل ايه؟"


def test_clean_repeated_punctuation():
    assert textproc.clean("عايز اروح!!!!") == "عايز اروح!"


def test_remove_fillers_optional():
    text = "يعني أنا عايز أروح، um the shop"
    assert "يعني" in textproc.clean(text)
    assert "يعني" not in textproc.clean(text, remove_fillers=True)
    assert "um" not in textproc.clean(text, remove_fillers=True)


def test_script_ratio_and_dir():
    assert textproc.script_ratio("أهلاً") == 1.0
    assert textproc.script_ratio("hello") == 0.0
    assert textproc.display_dir("مرحبا hello") == "rtl"
    assert textproc.display_dir("hello world")


def test_has_arabic():
    assert textproc.has_arabic("بنشتغل على Replit")
    assert not textproc.has_arabic("just english")


def test_split_by_script_mixed():
    parts = split_by_script("تعالوا نبني برنامج delivery app مع بعض")
    langs = [p[0] for p in parts]
    assert "ar" in langs and "en" in langs
    assert "".join(p[1] for p in parts).replace(" ", "") == "تعالوانبنيبرنامجdeliveryappمعبعض".replace(" ", "")


def test_split_by_script_pure():
    assert split_by_script("hello world")[0][0] == "en"
    assert split_by_script("مرحبا بالعالم")[0][0] == "ar"


def test_resample_changes_length():
    x = np.zeros(48000, dtype=np.float32)
    assert len(_resample(x, 48000, 16000)) == 16000


def test_trim_silence_keeps_voice():
    sr = 16000
    silence = np.zeros(sr, dtype=np.float32)
    voice = 0.2 * np.sin(2 * np.pi * 220 * np.arange(sr) / sr).astype(np.float32)
    out = trim_silence(np.concatenate([silence, voice, silence]), sr)
    assert len(out) < 3 * sr
    assert len(out) >= sr * 0.9


def test_trim_silence_empty_ok():
    assert len(trim_silence(np.zeros(0, dtype=np.float32))) == 0
