"""Sawtik — offline Arabic/English dictation. Entry point."""
from __future__ import annotations

import argparse
import sys

from PySide6.QtCore import QLocale, Qt
from PySide6.QtGui import QFont
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from . import config, tts
from .ui.theme import QSS
from .ui.window import MainWindow

SINGLE_INSTANCE_KEY = "sawtik-single-instance"


def _already_running() -> bool:
    sock = QLocalSocket()
    sock.connectToServer(SINGLE_INSTANCE_KEY)
    if sock.waitForConnected(300):
        sock.write(b"show")
        sock.flush()
        sock.waitForBytesWritten(300)
        sock.disconnectFromServer()
        return True
    return False


def selftest() -> int:
    """Headless check: transcribe the bundled test files."""
    import wave

    import numpy as np

    from .engines import Engine

    s = config.load_settings()
    eng = Engine(s)
    paths = ["data/testSTT.wav", "data/testSTTarabicwithenglish.wav", "data/testSTTonlyEN.wav"]
    for rel in paths:
        p = config.ROOT / rel
        if not p.exists():
            print(f"skip {rel}")
            continue
        with wave.open(str(p), "rb") as w:
            pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        lang = eng.resolve_language(pcm, s.language)
        res = eng.transcribe(pcm, lang)
        print(f"\n[{rel}] lang={lang} {len(pcm)/16000:.1f}s -> {res.seconds:.2f}s ({res.rtf:.1f}x)")
        print(res.text)
    eng.close()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return selftest()

    config.ensure_dirs()
    if _already_running():
        return 0
    tts.cleanup_stale_servers()

    # keep the desktop responsive: this process is background work
    try:
        import ctypes
        BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
        ctypes.windll.kernel32.SetPriorityClass(
            ctypes.windll.kernel32.GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS)
    except Exception:
        pass

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName("Sawtik")
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(QSS)

    font = QFont("Segoe UI", 10)
    font.setStyleStrategy(QFont.PreferAntialias)
    app.setFont(font)
    QLocale.setDefault(QLocale(QLocale.Arabic, QLocale.Egypt))

    server = QLocalServer()
    QLocalServer.removeServer(SINGLE_INSTANCE_KEY)
    server.listen(SINGLE_INSTANCE_KEY)

    settings = config.load_settings()
    win = MainWindow(settings)

    def _on_new_connection() -> None:
        conn = server.nextPendingConnection()
        if conn:
            conn.readyRead.connect(lambda: (win._show_window(), conn.disconnectFromServer()))

    server.newConnection.connect(_on_new_connection)
    app.aboutToQuit.connect(win.engine.close)
    app.aboutToQuit.connect(tts.shutdown_servers)
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
