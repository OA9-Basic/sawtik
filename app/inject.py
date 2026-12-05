"""Inject text into the focused window (clipboard + Ctrl+V) and feedback beeps."""
from __future__ import annotations

import ctypes
import time

_user32 = ctypes.windll.user32
_KEYEVENTF_KEYUP = 0x0002
_VK_CONTROL = 0x11
_VK_V = 0x56


def send_ctrl_v() -> None:
    _user32.keybd_event(_VK_CONTROL, 0, 0, 0)
    time.sleep(0.01)
    _user32.keybd_event(_VK_V, 0, 0, 0)
    time.sleep(0.01)
    _user32.keybd_event(_VK_V, 0, _KEYEVENTF_KEYUP, 0)
    _user32.keybd_event(_VK_CONTROL, 0, _KEYEVENTF_KEYUP, 0)


def paste_via_clipboard(text: str, set_clipboard) -> None:
    set_clipboard(text)
    time.sleep(0.04)
    send_ctrl_v()


def beep(kind: str = "start") -> None:
    try:
        import winsound
        if kind == "start":
            winsound.Beep(880, 70)
        elif kind == "stop":
            winsound.Beep(660, 80)
        elif kind == "error":
            winsound.Beep(320, 160)
        elif kind == "done":
            winsound.Beep(1040, 60)
    except Exception:
        pass


def beep_async(kind: str = "start") -> None:
    """Non-blocking beep so the GUI thread never waits on the speaker."""
    import threading
    threading.Thread(target=beep, args=(kind,), daemon=True).start()
