"""Global hotkey with tap-to-toggle and hold-to-talk.

Polling `GetAsyncKeyState` instead of the `keyboard` package: on Windows the
package reports the same scan codes for left and right Ctrl (so "right ctrl"
fires on every Ctrl+C), and its hook misses synthetic events. Win32 virtual-key
polling is exact, needs no hook and no admin rights.
"""
from __future__ import annotations

import ctypes
import sys
import threading
import time

from PySide6.QtCore import QObject, Signal

_IS_WIN = sys.platform == "win32"
if _IS_WIN:
    _user32 = ctypes.windll.user32
else:  # pragma: no cover - only used for tests on other platforms
    _user32 = None

try:
    import keyboard as _kb
except Exception:  # pragma: no cover
    _kb = None

# https://learn.microsoft.com/windows/win32/inputdev/virtual-key-codes
_KEYS: dict[str, tuple[int, ...]] = {
    "ctrl": (0x11,),
    "control": (0x11,),
    "left ctrl": (0xA2,),
    "right ctrl": (0xA3,),
    "alt": (0x12,),
    "left alt": (0xA4,),
    "right alt": (0xA5,),
    "alt gr": (0xA5,),
    "shift": (0x10,),
    "left shift": (0xA0,),
    "right shift": (0xA1,),
    "win": (0x5B, 0x5C),
    "windows": (0x5B, 0x5C),
    "left win": (0x5B,),
    "right win": (0x5C,),
    "space": (0x20,),
    "spacebar": (0x20,),
    "tab": (0x09,),
    "enter": (0x0D,),
    "return": (0x0D,),
    "esc": (0x1B,),
    "escape": (0x1B,),
    "backspace": (0x08,),
    "caps lock": (0x14,),
    "capslock": (0x14,),
    "insert": (0x2D,),
    "delete": (0x2E,),
    "home": (0x24,),
    "end": (0x23,),
    "page up": (0x21,),
    "page down": (0x22,),
    "up": (0x26,),
    "down": (0x28,),
    "left": (0x25,),
    "right": (0x27,),
    "pause": (0x13,),
    "scroll lock": (0x91,),
    "+": (0xBB,),
    "-": (0xBD,),
    ",": (0xBC,),
    ".": (0xBE,),
    "/": (0xBF,),
    ";": (0xBA,),
    "'": (0xDE,),
    "[": (0xDB,),
    "]": (0xDD,),
    "\\": (0xDC,),
    "`": (0xC0,),
    "*": (0x6A,),
    "num lock": (0x90,),
}
for _i in range(1, 25):
    _KEYS[f"f{_i}"] = (0x6F + _i,)
for _c in "abcdefghijklmnopqrstuvwxyz":
    _KEYS[_c] = (ord(_c.upper()),)
for _d in "0123456789":
    _KEYS[_d] = (ord(_d),)


def key_vks(part: str) -> tuple[int, ...]:
    """Virtual-key codes for one combo part ("right alt", "f8", "d", ...)."""
    part = part.strip().lower()
    if part in _KEYS:
        return _KEYS[part]
    if _kb is not None:  # last resort: let the keyboard package translate
        try:
            names: list[str] = []
            _kb.key_to_scan_codes(part)  # raises when unknown
            for name in _kb.all_modifiers:
                if name == part:
                    names.append(name)
        except Exception:
            pass
    return ()


def combo_vks(combo: str) -> list[tuple[int, ...]]:
    """One VK tuple per combo key, e.g. ctrl+alt+d -> [(0x11,), (0x12,), (0x44,)]."""
    out = []
    for part in [p.strip() for p in combo.split("+") if p.strip()]:
        vks = key_vks(part)
        if vks:
            out.append(vks)
    return out


def is_down(combo: str) -> bool:
    """True when every key of the combo is currently held."""
    vks = combo_vks(combo)
    if not vks:
        return False
    if _user32 is None:  # pragma: no cover
        try:
            return bool(_kb and _kb.is_pressed(combo))
        except Exception:
            return False
    return all(any(_user32.GetAsyncKeyState(vk) & 0x8000 for vk in group) for group in vks)


class HotkeyMonitor(QObject):
    """Emits tap / hold_start / hold_end for the configured combo."""

    tap = Signal()
    hold_start = Signal()
    hold_end = Signal()
    unavailable = Signal(str)

    POLL_S = 0.02  # 50 Hz: a 20 ms poll cannot miss a normal key press

    def __init__(self, combo: str, hold_ms: int = 320, parent=None):
        super().__init__(parent)
        self.combo = combo
        self.hold_ms = hold_ms
        self._codes = combo_vks(combo)
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._pressed = False
        self._pressed_at = 0.0
        self._holding = False
        if _user32 is None and _kb is None:
            self.unavailable.emit("hotkey غير متاح على النظام ده")

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        if self._thread is not None:
            return
        if not self._codes:
            self.unavailable.emit(f"مش فاهم الزرار: {self.combo}")
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._poll_loop, daemon=True,
                                        name="hotkey-poll")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread = None

    def set_combo(self, combo: str) -> None:
        self.combo = combo
        self._codes = combo_vks(combo)
        self._pressed = self._holding = False
        if not self._codes:
            self.unavailable.emit(f"مش فاهم الزرار: {combo}")

    # -- internals ---------------------------------------------------------
    def _poll_loop(self) -> None:
        while not self._stop.wait(self.POLL_S):
            down = is_down(self.combo)
            now = time.monotonic()
            if down and not self._pressed:
                self._pressed = True
                self._pressed_at = now
                self._holding = False
            elif down and self._pressed and not self._holding:
                if (now - self._pressed_at) * 1000 >= self.hold_ms:
                    self._holding = True
                    self.hold_start.emit()
            elif not down and self._pressed:
                self._pressed = False
                if self._holding:
                    self._holding = False
                    self.hold_end.emit()
                else:
                    self.tap.emit()
