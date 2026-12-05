"""Text cleanup for dictation output (Arabic + English, mixed friendly)."""
from __future__ import annotations

import re

_ARABIC = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")
_LATIN = re.compile(r"[A-Za-z]")
_DIACRITICS = re.compile(r"[\u064B-\u0652\u0670\u0640]")
_MULTISPACE = re.compile(r"[ \t\u00A0]+")
_SPACE_BEFORE_PUNCT = re.compile(r"\s+([،,.!?;:؛؟])")
_SPACE_AFTER_PUNCT = re.compile(r"([،,.!?;:؛؟])(?=[^\s\d])")
_REPEAT_PUNCT = re.compile(r"([،,.!?;:؛؟])\1+")

FILLERS_AR = ("يعني", "امم", "أمم", "ايه", "كده يعني")
FILLERS_EN = ("um", "uh", "erm", "hmm")


def has_arabic(text: str) -> bool:
    return bool(_ARABIC.search(text))


def script_ratio(text: str) -> float:
    letters = len(_ARABIC.findall(text)) + len(_LATIN.findall(text))
    if not letters:
        return 0.0
    return len(_ARABIC.findall(text)) / letters


def clean(text: str, *, remove_fillers: bool = False, punctuation_fix: bool = True) -> str:
    """Normalise spacing/punctuation without touching the words themselves."""
    if not text:
        return ""
    text = text.replace("\r", " ").replace("\n", " ")
    text = text.replace("\u200f", "").replace("\u200e", "")
    text = _MULTISPACE.sub(" ", text).strip()
    if punctuation_fix:
        text = _REPEAT_PUNCT.sub(r"\1", text)
        text = _SPACE_BEFORE_PUNCT.sub(r"\1", text)
        text = _SPACE_AFTER_PUNCT.sub(r"\1 ", text)
        text = _MULTISPACE.sub(" ", text).strip()
    if remove_fillers:
        for word in FILLERS_AR + FILLERS_EN:
            text = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)[،,.]?\s*", "", text, flags=re.IGNORECASE)
        text = _MULTISPACE.sub(" ", text).strip()
    return text


def strip_diacritics(text: str) -> str:
    return _DIACRITICS.sub("", text)


def ends_sentence(text: str) -> bool:
    return bool(text) and text[-1] in ".!?؟…"


def add_terminal_punctuation(text: str) -> str:
    text = clean(text)
    if text and not ends_sentence(text):
        text += "." if not has_arabic(text) else "."
    return text


def smart_join(parts: list[str]) -> str:
    out = ""
    for p in (x.strip() for x in parts):
        if not p:
            continue
        if not out:
            out = p
        elif out[-1] in "،,.!?؛:؟" or p[0] in "،,.!?؛:؟":
            out += p
        elif has_arabic(out[-1]) != has_arabic(p[0]):
            out += " " + p
        else:
            out += " " + p
    return clean(out)


def display_dir(text: str) -> str:
    return "rtl" if script_ratio(text) >= 0.5 else "ltr"
