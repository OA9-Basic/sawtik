"""Always-on-top listening pill with live preview text."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QWidget

from .theme import ACCENT, BG, CARD2, DANGER, MUTED, TEXT


class Overlay(QWidget):
    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._state = "idle"
        self._text = ""
        self._level = 0.0
        self._secs = 0.0
        self.resize(620, 104)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)
        self._anim = QTimer(self)
        self._anim.setInterval(60)
        self._anim.timeout.connect(self.update)

    # -- API --------------------------------------------------------------
    def set_state(self, state: str) -> None:
        self._state = state
        if state == "idle":
            self._hide_timer.start(500)
        else:
            self._hide_timer.stop()
            self.show_overlay()
        self.update()

    def set_partial(self, text: str) -> None:
        self._text = text.strip()
        if self._text:
            self._hide_timer.stop()
            self.show_overlay()
        self.update()

    def set_level(self, level: float) -> None:
        self._level = level

    def set_seconds(self, secs: float) -> None:
        self._secs = secs

    def show_overlay(self) -> None:
        screen = QApplication.screenAt(self.cursor().pos()) or QApplication.primaryScreen()
        geo = screen.availableGeometry()
        self.move(geo.center().x() - self.width() // 2, geo.bottom() - self.height() - 56)
        if not self.isVisible():
            self.show()
            self.raise_()
        self._anim.start()

    # -- painting ---------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(2, 2, self.width() - 4, self.height() - 4)
        path = QPainterPath()
        path.addRoundedRect(rect, 18, 18)
        p.fillPath(path, QColor(BG).darker(102))
        p.setPen(QPen(QColor("#2a3441"), 1))
        p.drawPath(path)

        # pulse dot
        dot_color = DANGER if self._state == "recording" else (ACCENT if self._state == "finishing" else MUTED)
        alpha = 160
        if self._state == "recording":
            alpha = 190 + int(60 * abs(self._level))
        p.setBrush(QColor(dot_color))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QRectF(22, 24, 12, 12))

        # timer
        p.setPen(QColor(MUTED))
        f = QFont("Segoe UI", 9)
        p.setFont(f)
        p.drawText(QRectF(44, 18, 90, 24), Qt.AlignLeft | Qt.AlignVCenter, f"{self._secs:0.1f}s")

        # live text
        p.setPen(QColor(TEXT))
        f2 = QFont("Segoe UI", 12)
        p.setFont(f2)
        text = self._text or ("بيسمع…" if self._state == "recording" else "بيفرّغ…")
        metrics = p.fontMetrics()
        avail = self.width() - 60
        elided = metrics.elidedText(text, Qt.ElideLeft, avail)
        p.drawText(QRectF(30, 44, avail, 46), Qt.AlignLeft | Qt.AlignVCenter, elided)

        # level bars
        p.setPen(Qt.NoPen)
        bar_w, gap = 3, 3
        n = 14
        base_x = self.width() - 22 - n * (bar_w + gap)
        for i in range(n):
            h = 6 + int(22 * min(1.0, self._level) * (0.5 + 0.5 * abs((i % 7) - 3) / 3))
            x = base_x + i * (bar_w + gap)
            p.setBrush(QColor(ACCENT if self._state != "idle" else "#2a3441"))
            p.drawRoundedRect(QRectF(x, 52 - h / 2, bar_w, h), 1.5, 1.5)
