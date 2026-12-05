"""Simulate real key presses with Win32 keybd_event and check HotkeyMonitor.

Synthetic keybd_event input updates the async key state exactly like a physical
key, so this verifies the same code path the app uses.
"""
import ctypes
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QCoreApplication, QTimer  # noqa: E402

from app.hotkey import HotkeyMonitor, is_down  # noqa: E402

KEYEVENTF_KEYUP = 0x0002
u32 = ctypes.windll.user32

COMBO = sys.argv[1] if len(sys.argv) > 1 else "f8"
VK = int(sys.argv[2], 0) if len(sys.argv) > 2 else 0x77  # F8


def down():
    u32.keybd_event(VK, 0, 0, 0)


def up():
    u32.keybd_event(VK, 0, KEYEVENTF_KEYUP, 0)


app = QCoreApplication([])
h = HotkeyMonitor(COMBO, 300)
h.tap.connect(lambda: print("TAP"))
h.hold_start.connect(lambda: print("HOLD_START"))
h.hold_end.connect(lambda: print("HOLD_END"))
h.unavailable.connect(lambda m: print("UNAVAILABLE", m))
h.start()


def tap():
    down()
    QTimer.singleShot(60, up)
    print("sent tap")


def hold():
    down()
    QTimer.singleShot(700, lambda: (up(), print("sent hold")))


def check_state():
    down()
    print("is_down while held:", is_down(COMBO))
    up()


QTimer.singleShot(400, check_state)
QTimer.singleShot(800, tap)
QTimer.singleShot(1800, hold)
QTimer.singleShot(3000, app.quit)
app.exec()
h.stop()
print("done")
