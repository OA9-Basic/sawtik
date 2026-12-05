"""Main window."""
from __future__ import annotations

import datetime as dt

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QMainWindow, QMenu, QPlainTextEdit, QProgressBar, QPushButton, QSystemTrayIcon,
    QVBoxLayout, QWidget,
)

from .. import config, inject, textproc, tts
from ..__init__ import __version__
from ..config import MODEL_SPECS, Settings, installed
from ..controller import IDLE, RECORDING, Controller, load_history
from ..engines import Engine
from ..hotkey import HotkeyMonitor
from .overlay import Overlay
from .settings import SettingsDialog
from .theme import ACCENT, DANGER, MUTED, QSS


def make_icon() -> QIcon:
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor("#14b8a6"))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(4, 4, 56, 56, 16, 16)
    p.setBrush(QColor("#06231f"))
    p.drawRoundedRect(26, 14, 12, 24, 6, 6)
    p.setBrush(QColor("#06231f"))
    p.drawRoundedRect(20, 34, 24, 6, 3, 3)
    p.drawRoundedRect(30, 40, 4, 8, 2, 2)
    p.end()
    return QIcon(pm)


class MainWindow(QMainWindow):
    ready_changed = Signal(bool)

    def __init__(self, settings: Settings):
        super().__init__()
        self.s = settings
        self.engine = Engine(settings)
        self.controller = Controller(settings, self.engine)
        self.tts = tts.make(settings)
        self.overlay = Overlay()
        self._last_text = ""
        self._ready = False

        self.setWindowTitle(f"صوتك — تفريغ كلام أوفلاين  v{__version__}")
        self.setWindowIcon(make_icon())
        self.resize(860, 720)
        self.setLayoutDirection(Qt.RightToLeft)
        self._build_ui()
        self._build_tray()
        self._connect()

        self.hotkey = HotkeyMonitor(settings.hotkey, settings.hold_ms, self)
        self.hotkey.tap.connect(self.controller.on_tap)
        self.hotkey.hold_start.connect(self.controller.on_hold_start)
        self.hotkey.hold_end.connect(self.controller.on_hold_end)
        self.hotkey.unavailable.connect(lambda m: self._set_status(f"Hotkey: {m}"))
        self.hotkey.start()

        self._load_models_async()
        QTimer.singleShot(900, self._maybe_onboard)

    def _maybe_onboard(self) -> None:
        if any(self.engine.available(k) for k in ("cohere", "whisper", "nemotron")):
            return
        from PySide6.QtWidgets import QMessageBox
        box = QMessageBox(self)
        box.setWindowTitle("محتاج تحمّل المودلات مرة واحدة")
        box.setText("التطبيق شغّال، لكن محتاج مودل تفريغ كلام.\n"
                    "افتح الإعدادات ← المودلات وحمّل:\n"
                    "• Cohere Arabic (الأدق)\n• Nemotron (الكتابة اللحظية)\n• LangID و VAD\n\n"
                    "التحميل مرة واحدة بس وبعدها كله أوفلاين.")
        box.setStandardButtons(QMessageBox.Open | QMessageBox.Close)
        box.button(QMessageBox.Open).setText("افتح الإعدادات")
        box.button(QMessageBox.Close).setText("بعدين")
        if box.exec() == QMessageBox.Open:
            self.open_settings()

    # -- UI ----------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(22, 18, 22, 16)
        root.setSpacing(14)

        header = QHBoxLayout()
        titles = QVBoxLayout()
        title = QLabel("صوتك")
        title.setObjectName("title")
        sub = QLabel("اتكلّم عربي أو إنجليزي — يتحوّل نص ويلصق لوحده. كله أوفلاين.")
        sub.setObjectName("subtitle")
        titles.addWidget(title)
        titles.addWidget(sub)
        header.addLayout(titles)
        header.addStretch(1)
        self.badge = QLabel("بيجهّز…")
        self.badge.setObjectName("pill")
        self.badge.setFixedHeight(26)
        self.badge.setAlignment(Qt.AlignCenter)
        header.addWidget(self.badge, 0, Qt.AlignTop)
        root.addLayout(header)

        # capture card
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(18, 14, 18, 14)
        cl.setSpacing(10)

        top = QHBoxLayout()
        self.btn_rec = QPushButton("● ابدأ الكلام")
        self.btn_rec.setObjectName("primary")
        self.btn_rec.setMinimumHeight(46)
        self.btn_rec.clicked.connect(self.controller.toggle)
        self.timer_lbl = QLabel("00.0s")
        self.timer_lbl.setObjectName("muted")
        self.state_lbl = QLabel("جاهز")
        self.state_lbl.setObjectName("muted")
        top.addWidget(self.btn_rec)
        top.addSpacing(8)
        top.addWidget(self.timer_lbl)
        top.addStretch(1)
        top.addWidget(self.state_lbl)
        cl.addLayout(top)

        self.meter = QProgressBar()
        self.meter.setRange(0, 100)
        self.meter.setTextVisible(False)
        self.meter.setFixedHeight(8)
        cl.addWidget(self.meter)

        self.hotkey_hint = QLabel("")
        self.hotkey_hint.setObjectName("hint")
        cl.addWidget(self.hotkey_hint)
        root.addWidget(card)

        # text area
        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText("النص هيظهر هنا… دوس الزرار أو الـhotkey واتكلم.")
        self.editor.setMinimumHeight(180)
        root.addWidget(self.editor, 1)

        actions = QHBoxLayout()
        self.btn_copy = QPushButton("نسخ")
        self.btn_copy.clicked.connect(self.copy_text)
        self.btn_speak = QPushButton("🔊 اسمع")
        self.btn_speak.clicked.connect(self.speak_text)
        self.btn_clear = QPushButton("مسح")
        self.btn_clear.clicked.connect(self.clear_text)
        self.btn_settings = QPushButton("⚙ الإعدادات")
        self.btn_settings.setObjectName("ghost")
        self.btn_settings.clicked.connect(self.open_settings)
        self.btn_cancel = QPushButton("إلغاء")
        self.btn_cancel.setObjectName("danger")
        self.btn_cancel.clicked.connect(self.controller.cancel)
        self.btn_cancel.hide()
        actions.addWidget(self.btn_copy)
        actions.addWidget(self.btn_speak)
        actions.addWidget(self.btn_clear)
        actions.addStretch(1)
        actions.addWidget(self.btn_cancel)
        actions.addWidget(self.btn_settings)
        root.addLayout(actions)

        # history
        hh = QHBoxLayout()
        hl = QLabel("آخر الكلام")
        hl.setObjectName("muted")
        self.btn_clear_hist = QPushButton("مسح السجل")
        self.btn_clear_hist.setObjectName("ghost")
        self.btn_clear_hist.clicked.connect(self.clear_history)
        hh.addWidget(hl)
        hh.addStretch(1)
        hh.addWidget(self.btn_clear_hist)
        root.addLayout(hh)

        self.history = QListWidget()
        self.history.setMaximumHeight(150)
        self.history.setMinimumHeight(90)
        self.history.itemDoubleClicked.connect(self._history_clicked)
        root.addWidget(self.history)

        self.status = QLabel("")
        self.status.setObjectName("hint")
        root.addWidget(self.status)

        self.setCentralWidget(central)
        self._refresh_history()
        self._update_hotkey_hint()

    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(make_icon(), self)
        menu = QMenu()
        act_show = QAction("افتح صوتك", self)
        act_show.triggered.connect(self._show_window)
        act_rec = QAction("ابدأ / وقّف التسجيل", self)
        act_rec.triggered.connect(self.controller.toggle)
        act_settings = QAction("الإعدادات", self)
        act_settings.triggered.connect(self.open_settings)
        act_quit = QAction("خروج", self)
        act_quit.triggered.connect(QApplication.quit)
        menu.addAction(act_show)
        menu.addAction(act_rec)
        menu.addSeparator()
        menu.addAction(act_settings)
        menu.addAction(act_quit)
        self.tray.setContextMenu(menu)
        self.tray.setToolTip("صوتك — جاهز")
        self.tray.activated.connect(lambda reason: self._show_window() if reason == QSystemTrayIcon.DoubleClick else None)
        self.tray.show()

    def _connect(self) -> None:
        c = self.controller
        c.state_changed.connect(self._on_state)
        c.partial.connect(self._on_partial)
        c.final.connect(self._on_final)
        c.level.connect(self._on_level)
        c.error.connect(self._on_error)
        c.recorded_seconds.connect(self._on_seconds)
        c.history_changed.connect(self._refresh_history)

    # -- model loading -----------------------------------------------------
    def _load_models_async(self) -> None:
        from PySide6.QtCore import QRunnable, QThreadPool

        class Task(QRunnable):
            def __init__(self, engine):
                super().__init__()
                self.engine = engine

            def run(self):
                self.engine.warmup()

        self._warm_task = Task(self.engine)
        QThreadPool.globalInstance().start(self._warm_task)
        self._poll_ready()

    def _poll_ready(self) -> None:
        missing = [m for m in MODEL_SPECS if m.default and not installed(m)]
        if missing:
            self.badge.setText(f"ناقص {len(missing)} مودل")
            self._set_status("افتح الإعدادات ← المودلات لتحميل المودلات الناقصة")
            QTimer.singleShot(3000, self._poll_ready)
            return
        if any(self.engine.available(k) for k in ("cohere", "whisper", "nemotron")):
            self._ready = True
            self.badge.setText("جاهز • أوفلاين")
            self._set_status("دوس الزرار أو الـhotkey واتكلم")
            self.ready_changed.emit(True)
            if not getattr(self, "_tts_prewarmed", False) and self.s.tts_prewarm:
                self._tts_prewarmed = True
                QTimer.singleShot(6000, lambda: tts.prewarm(self.s))
        else:
            self.badge.setText("مفيش مودل")
            QTimer.singleShot(3000, self._poll_ready)

    # -- slots -------------------------------------------------------------
    def _on_state(self, state: str) -> None:
        if state == "starting":
            self.btn_rec.setText("… بيبدأ")
            self.btn_rec.setObjectName("primary")
            self.btn_rec.setEnabled(False)
            self.state_lbl.setText("بيجهّز المايك…")
            if self.s.overlay:
                self.overlay.set_state("recording")
        elif state == RECORDING:
            self.btn_rec.setText("■ وقّف")
            self.btn_rec.setObjectName("danger")
            self.btn_cancel.show()
            self.state_lbl.setText("بيسمع…")
            if self.s.overlay:
                self.overlay.set_state("recording")
        elif state == "finishing":
            self.btn_rec.setText("… بيفرّغ")
            self.btn_rec.setObjectName("primary")
            self.btn_rec.setEnabled(False)
            self.btn_cancel.hide()
            self.state_lbl.setText("بيفرّغ…")
            if self.s.overlay:
                self.overlay.set_state("finishing")
        else:
            self.btn_rec.setText("● ابدأ الكلام")
            self.btn_rec.setObjectName("primary")
            self.btn_rec.setEnabled(True)
            self.btn_cancel.hide()
            self.state_lbl.setText("جاهز")
            self.meter.setValue(0)
            if self.s.overlay:
                self.overlay.set_state("idle")
        self.btn_rec.style().unpolish(self.btn_rec)
        self.btn_rec.style().polish(self.btn_rec)

    def _on_partial(self, text: str) -> None:
        if text and text != self.editor.toPlainText():
            self.editor.setPlainText(text)
        if self.s.overlay:
            self.overlay.set_partial(text)

    def _on_final(self, text: str) -> None:
        self._last_text = text
        self.editor.setPlainText(text)
        self._set_status(f"تم • {len(text)} حرف")

    def _on_level(self, level: float) -> None:
        self.meter.setValue(int(level * 100))
        if self.s.overlay:
            self.overlay.set_level(level)

    def _on_seconds(self, secs: float) -> None:
        self.timer_lbl.setText(f"{secs:0.1f}s")
        if self.s.overlay:
            self.overlay.set_seconds(secs)

    def _on_error(self, msg: str) -> None:
        self._set_status(f"خطأ: {msg}")
        self.state_lbl.setText("خطأ")

    def _set_status(self, text: str) -> None:
        self.status.setText(text)

    def _update_hotkey_hint(self) -> None:
        self.hotkey_hint.setText(
            f"Hotkey: {self.s.hotkey}  ·  دوسة سريعة = بدء/إيقاف  ·  ضغط مطوّل = كلام مستمر"
        )

    # -- actions -----------------------------------------------------------
    def copy_text(self) -> None:
        text = self.editor.toPlainText().strip() or self._last_text
        if text:
            QApplication.clipboard().setText(text)
            self._set_status("اتنسخ في الـclipboard ✓")

    def speak_text(self) -> None:
        text = self.editor.toPlainText().strip() or self._last_text
        if not text:
            return
        if self.s.tts_engine == "none":
            self._set_status("الصوت متوقف من الإعدادات")
            return
        if self.tts is None:
            self.tts = tts.make(self.s)
        if self.tts is None:
            return
        if isinstance(self.tts, (tts.EgyptianTTS, tts.ChatterboxTTS)):
            ok, msg = type(self.tts).ready()
            if not ok:
                self._set_status(f"{msg} — من الإعدادات ← الصوت")
                return
        self.tts.speak(text)
        self._set_status("بيشتغل الصوت…" if tts.is_warm()
                         else "بيجهّز محرك الصوت… أول مرة ممكن تاخد دقيقة")

    def clear_text(self) -> None:
        self.editor.clear()
        self._last_text = ""
        self._set_status("جاهز")

    def _refresh_history(self) -> None:
        self.history.clear()
        for e in load_history(self.s.history_limit):
            when = dt.datetime.fromtimestamp(e.ts).strftime("%H:%M")
            preview = e.text.replace("\n", " ")[:110]
            item = QListWidgetItem(f"{when}  ·  {preview}")
            item.setData(Qt.UserRole, e.text)
            if not textproc.has_arabic(e.text):
                item.setTextAlignment(Qt.AlignLeft)
            self.history.addItem(item)

    def _history_clicked(self, item: QListWidgetItem) -> None:
        text = item.data(Qt.UserRole) or item.text()
        self.editor.setPlainText(text)
        QApplication.clipboard().setText(text)
        self._set_status("اتنسخ من السجل ✓")

    def clear_history(self) -> None:
        config.HISTORY_PATH.unlink(missing_ok=True)
        self._refresh_history()

    def open_settings(self) -> None:
        dlg = SettingsDialog(self.s, self)
        if dlg.exec():
            new = dlg.result_settings()
            self._apply_settings(new)

    def _apply_settings(self, new: Settings) -> None:
        engine_changed = new.backend != self.s.backend or new.threads != self.s.threads
        tts_changed = (new.tts_engine != self.s.tts_engine
                       or new.tts_voice_desc != self.s.tts_voice_desc
                       or new.tts_speaker_wav != self.s.tts_speaker_wav
                       or new.threads != self.s.threads)
        self.s = new
        config.save_settings(new)
        self.controller.set_settings(new)
        self.hotkey.set_combo(new.hotkey)
        self.hotkey.hold_ms = new.hold_ms
        self._update_hotkey_hint()
        if tts_changed:
            tts.shutdown_servers()
        self.tts = tts.make(new)
        if engine_changed:
            self._reload_engine()
        self._set_status("اتحفظت الإعدادات ✓")

    def _reload_engine(self) -> None:
        from PySide6.QtCore import QRunnable, QThreadPool

        old = self.engine
        self.engine = Engine(self.s)
        self.controller.engine = self.engine
        self._ready = False
        self.badge.setText("بيجهّز…")

        class Task(QRunnable):
            def __init__(self, new_engine, old_engine):
                super().__init__()
                self.new_engine = new_engine
                self.old_engine = old_engine

            def run(self):
                try:
                    self.old_engine.close()
                except Exception:
                    pass
                self.new_engine.warmup()

        self._warm_task = Task(self.engine, old)
        QThreadPool.globalInstance().start(self._warm_task)
        QTimer.singleShot(1500, self._poll_ready)

    # -- window/tray -------------------------------------------------------
    def _show_window(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event) -> None:  # noqa: N802
        event.ignore()
        self.hide()
        self.tray.showMessage("صوتك", "شغّال في الخلفية. دوس الـhotkey واتكلم.", QSystemTrayIcon.Information, 2500)