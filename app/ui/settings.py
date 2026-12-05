"""Settings dialog with model manager, TTS and microphone pages."""
from __future__ import annotations

import threading
from dataclasses import replace

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton, QSpinBox,
    QTabWidget, QVBoxLayout, QWidget,
)

from .. import config, tts
from ..__init__ import __version__
from ..audio import input_devices
from ..config import MODEL_SPECS, Settings, installed, model_path
from .theme import ACCENT, MUTED

HOTKEYS = ["ctrl+alt+d", "ctrl+alt+s", "right alt", "ctrl+shift+space", "f8", "f9", "right ctrl"]


class _DlSignals(QObject):
    progress = Signal(int, int)
    done = Signal(bool, str)


class _DownloadTask(QRunnable):
    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.signals = _DlSignals()

    def run(self):
        try:
            self.fn(self.signals.progress.emit)
            self.signals.done.emit(True, "")
        except Exception as e:  # noqa: BLE001
            self.signals.done.emit(False, str(e))


class ModelRow(QWidget):
    def __init__(self, spec):
        super().__init__()
        self.spec = spec
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 4)
        self.status = QLabel()
        self.status.setObjectName("muted")
        self.btn = QPushButton("تحميل")
        self.btn.setFixedWidth(90)
        self.bar = QProgressBar()
        self.bar.setFixedWidth(150)
        self.bar.hide()
        lay.addWidget(self.status, 1)
        lay.addWidget(self.bar)
        lay.addWidget(self.btn)
        self.btn.clicked.connect(self.download)
        self.refresh()

    def refresh(self):
        size = f"\u2066{self.spec.size_mb:,} MB\u2069"
        if installed(self.spec):
            self.status.setText(f"✓ {self.spec.label}  ·  {size}")
            self.btn.setText("موجود")
            self.btn.setEnabled(False)
        else:
            self.status.setText(f"— {self.spec.label}  ·  {size}")
            self.btn.setText("تحميل")
            self.btn.setEnabled(True)

    def download(self):
        self.btn.setEnabled(False)
        self.bar.setValue(0)
        self.bar.show()
        from ..downloader import download_file

        def job(progress):
            download_file(self.spec.repo, self.spec.filename, config.MODELS_DIR, progress)

        task = _DownloadTask(job)
        task.signals.progress.connect(self._on_progress)
        task.signals.done.connect(self._on_done)
        self._task = task
        QThreadPool.globalInstance().start(task)

    def _on_progress(self, got, total):
        if total:
            self.bar.setMaximum(total)
            self.bar.setValue(got)

    def _on_done(self, ok, err):
        self.bar.hide()
        if ok:
            self.refresh()
        else:
            self.btn.setEnabled(True)
            self.status.setText(f"فشل: {err[:80]}")


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.s = replace(settings)
        self.setWindowTitle(f"الإعدادات — v{__version__}")
        self.setMinimumWidth(680)
        self.setLayoutDirection(Qt.RightToLeft)

        root = QVBoxLayout(self)
        tabs = QTabWidget()
        root.addWidget(tabs)
        tabs.addTab(self._general_tab(), "عام")
        tabs.addTab(self._models_tab(), "المودلات")
        tabs.addTab(self._tts_tab(), "الصوت")
        tabs.addTab(self._mic_tab(), "المايك")

        box = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        box.button(QDialogButtonBox.Save).setText("حفظ")
        box.button(QDialogButtonBox.Cancel).setText("إلغاء")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        root.addWidget(box)

    # -- tabs -------------------------------------------------------------
    def _general_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(12)

        self.hotkey = QComboBox()
        self.hotkey.addItems(HOTKEYS)
        if self.s.hotkey not in HOTKEYS:
            self.hotkey.addItem(self.s.hotkey)
        self.hotkey.setCurrentText(self.s.hotkey)
        form.addRow("زرار التشغيل (دوسة = بدء/إيقاف، ضغط مطوّل = كلام مستمر)", self.hotkey)

        self.hold = QSpinBox()
        self.hold.setRange(150, 1200)
        self.hold.setSingleStep(20)
        self.hold.setValue(self.s.hold_ms)
        self.hold.setSuffix(" ms")
        form.addRow("مدة الضغط اللي يحوّل لوضع الاستمرار", self.hold)

        self.lang = QComboBox()
        for value, label in (("auto", "تلقائي"), ("ar", "عربي"), ("en", "English"), ("mixed", "عربي + إنجليزي مع بعض")):
            self.lang.addItem(label, value)
        self.lang.setCurrentIndex(max(0, self.lang.findData(self.s.language)))
        form.addRow("اللغة", self.lang)

        self.auto_paste = QCheckBox("ألصق النص في البرنامج اللي شغّال + احفظه في الـclipboard")
        self.auto_paste.setChecked(self.s.auto_paste)
        form.addRow("", self.auto_paste)

        self.auto_stop = QCheckBox("أوقف التسجيل لوحده بعد السكوت")
        self.auto_stop.setChecked(self.s.auto_stop_silence)
        form.addRow("", self.auto_stop)

        self.silence = QSpinBox()
        self.silence.setRange(400, 5000)
        self.silence.setSingleStep(100)
        self.silence.setValue(self.s.silence_ms)
        self.silence.setSuffix(" ms")
        form.addRow("مدة السكوت اللي توقف التسجيل", self.silence)

        self.beep = QCheckBox("أصوات تنبيه عند البدء والانتهاء")
        self.beep.setChecked(self.s.play_beep)
        form.addRow("", self.beep)

        self.overlay = QCheckBox("نافذة عائمة تعرض الكلام لحظيًا")
        self.overlay.setChecked(self.s.overlay)
        form.addRow("", self.overlay)

        self.threads = QSpinBox()
        self.threads.setRange(0, 32)
        self.threads.setValue(self.s.threads)
        self.threads.setSpecialValueText("تلقائي")
        form.addRow("عدد أنوية المعالج", self.threads)

        self.backend = QComboBox()
        for value, label in (("cpu", "CPU (أسرع وأثبت)"), ("vulkan", "Vulkan GPU (تجريبي)")):
            self.backend.addItem(label, value)
        self.backend.setCurrentIndex(max(0, self.backend.findData(self.s.backend)))
        form.addRow("المعالج", self.backend)

        return w

    def _models_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        note = QLabel("المودلات تُحمّل مرة واحدة وتشتغل أوفلاين. التحميل بيتم على أجزاء وممكن يكمّل لو اتقطع.")
        note.setWordWrap(True)
        note.setObjectName("muted")
        lay.addWidget(note)
        self.rows = []
        for spec in MODEL_SPECS:
            row = ModelRow(spec)
            self.rows.append(row)
            lay.addWidget(row)
        lay.addStretch(1)
        return w

    def _tts_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        self.tts_engine = QComboBox()
        self.tts_engine.addItem("مصري طبيعي (VoxCPM2) — موصى به", "egyptian")
        self.tts_engine.addItem("Chatterbox — إنجليزي ممتاز", "chatterbox")
        self.tts_engine.addItem("بدون", "none")
        self.tts_engine.setCurrentIndex(max(0, self.tts_engine.findData(self.s.tts_engine)))
        form.addRow("محرك الصوت", self.tts_engine)

        self.tts_engine_row = QWidget()
        row = QHBoxLayout(self.tts_engine_row)
        row.setContentsMargins(0, 0, 0, 0)
        self.btn_llama = QPushButton("تحميل محرك llama-tts")
        self.btn_llama.clicked.connect(self._install_llama)
        self.btn_cb = QPushButton("تحميل المودل")
        self.btn_cb.clicked.connect(self._install_llama_model)
        self.btn_test = QPushButton("تجربة")
        self.btn_test.clicked.connect(self._test_tts)
        row.addWidget(self.btn_llama)
        row.addWidget(self.btn_cb)
        row.addWidget(self.btn_test)
        row.addStretch(1)
        form.addRow("", self.tts_engine_row)

        # Piper leftovers kept as plain data holders for old settings.json files;
        # the engine is no longer offered in the UI.
        self.voice_ar = QComboBox()
        self.voice_ar.addItem("ar_JO-kareem-medium", "ar_JO-kareem-medium")
        self.voice_en = QComboBox()
        self.voice_en.addItem("en_US-lessac-medium", "en_US-lessac-medium")
        self.speed = QDoubleSpinBox()
        self.speed.setRange(0.5, 2.0)
        self.speed.setSingleStep(0.05)
        self.speed.setValue(self.s.tts_speed)

        # optional voice cloning (Chatterbox / Egyptian VoxCPM)
        clone = QWidget()
        crow = QVBoxLayout(clone)
        crow.setContentsMargins(0, 0, 0, 0)
        prow2 = QHBoxLayout()
        self.speaker_edit = QLineEdit(self.s.tts_speaker_wav)
        self.speaker_edit.setPlaceholderText("ملف wav/mp3 قصير لصوتك (اختياري)")
        self.speaker_edit.setReadOnly(True)
        self.btn_pick_speaker = QPushButton("اختار ملف…")
        self.btn_pick_speaker.clicked.connect(self._pick_speaker)
        self.btn_clear_speaker = QPushButton("امسح")
        self.btn_clear_speaker.clicked.connect(lambda: self.speaker_edit.setText(""))
        prow2.addWidget(self.speaker_edit, 1)
        prow2.addWidget(self.btn_pick_speaker)
        prow2.addWidget(self.btn_clear_speaker)
        self.speaker_text = QLineEdit(self.s.tts_speaker_text)
        self.speaker_text.setPlaceholderText("لو الملف فيه كلام: اكتب اللي بيتقال فيه (يساعد على الاستنساخ)")
        crow.addLayout(prow2)
        crow.addWidget(self.speaker_text)
        self.clone_row = clone
        form.addRow("تقليد صوت (اختياري)", clone)

        voice = QWidget()
        vf = QFormLayout(voice)
        vf.setContentsMargins(0, 0, 0, 0)
        self.voice_preset = QComboBox()
        for label, key in (("زي الحالي (بدون وصف)", "current"),
                           ("راجل", "male"),
                           ("بنت", "female"),
                           ("راجل راوي — أعمق", "narrator"),
                           ("مخصص", "custom")):
            self.voice_preset.addItem(label, key)
        self.voice_desc = QLineEdit(self.s.tts_voice_desc)
        self.voice_desc.setPlaceholderText("A young Egyptian man, friendly and natural")
        self.voice_desc.setLayoutDirection(Qt.LeftToRight)
        self.voice_preset.currentIndexChanged.connect(self._apply_voice_preset)
        vf.addRow("نوع الصوت", self.voice_preset)
        vf.addRow("وصف الصوت (بالإنجليزي)", self.voice_desc)
        self.voice_desc_row = voice
        form.addRow("", voice)

        tuning = QWidget()
        trow = QFormLayout(tuning)
        trow.setContentsMargins(0, 0, 0, 0)
        self.speed.setRange(0.7, 1.8)
        self.speed.setSingleStep(0.05)
        self.speed.setSuffix("×")
        self.speed.setValue(self.s.tts_speed)
        self.pitch = QDoubleSpinBox()
        self.pitch.setRange(-6.0, 6.0)
        self.pitch.setSingleStep(0.5)
        self.pitch.setSuffix(" نصف درجة")
        self.pitch.setValue(self.s.tts_pitch)
        trow.addRow("سرعة الكلام", self.speed)
        trow.addRow("حدة الصوت (لو الصوت ضخم ارفعها)", self.pitch)
        self.prewarm = QCheckBox("جهّز محرك الصوت في الخلفية بعد التشغيل (أول «اسمع» يبقى فوري)")
        self.prewarm.setChecked(self.s.tts_prewarm)
        trow.addRow("", self.prewarm)
        self.tuning_row = tuning
        form.addRow("", tuning)

        self.tts_status = QLabel("")
        self.tts_status.setObjectName("hint")
        self.tts_status.setWordWrap(True)
        form.addRow("", self.tts_status)
        self._tasks: set = set()
        self.tts_engine.currentIndexChanged.connect(self._sync_tts_rows)
        QTimer.singleShot(0, self._sync_tts_rows)
        self._init_voice_preset()
        return w

    def _init_voice_preset(self):
        desc = (self.s.tts_voice_desc or "").strip().lower()
        self.voice_preset.blockSignals(True)
        for key, (preset_desc, _pitch) in self.VOICE_PRESETS.items():
            if preset_desc.lower() == desc:
                self.voice_preset.setCurrentIndex(self.voice_preset.findData(key))
                break
        else:
            self.voice_preset.setCurrentIndex(self.voice_preset.findData("custom"))
        self.voice_preset.blockSignals(False)
        self.voice_desc.setReadOnly(self.voice_preset.currentData() != "custom")

    def _sync_tts_rows(self):
        engine = self.tts_engine.currentData()
        self.tts_engine_row.setVisible(engine in ("chatterbox", "egyptian"))
        self.clone_row.setVisible(engine in ("chatterbox", "egyptian"))
        self.voice_desc_row.setVisible(engine == "egyptian")
        self.tuning_row.setVisible(engine != "none")
        self.btn_cb.setText("تحميل مودل مصري (~3.6GB)" if engine == "egyptian"
                            else "تحميل مودل Chatterbox (~1.1GB)")
        self._refresh_tts_status()

    # -- voice presets ------------------------------------------------------
    VOICE_PRESETS = {
        "current": ("", 2.0),
        "male": ("A young Egyptian man, friendly and natural, calm", 0.0),
        "female": ("A young Egyptian woman, friendly and natural, warm", 0.0),
        "narrator": ("A middle-aged Egyptian male narrator, deep but clear", -1.0),
    }

    def _apply_voice_preset(self):
        key = self.voice_preset.currentData()
        if key in self.VOICE_PRESETS:
            desc, pitch = self.VOICE_PRESETS[key]
            self.voice_desc.setText(desc)
            self.pitch.setValue(pitch)
        self.voice_desc.setReadOnly(key != "custom")

    def _pick_speaker(self):
        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getOpenFileName(self, "اختار ملف صوت", "", "Audio (*.wav *.mp3 *.flac *.m4a *.ogg)")
        if path:
            self.speaker_edit.setText(path)

    def _mic_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        self.device = QComboBox()
        self.device.addItem("الافتراضي", None)
        for idx, name in input_devices():
            self.device.addItem(f"{idx}: {name}", idx)
        if self.s.input_device is not None:
            i = self.device.findData(self.s.input_device)
            if i >= 0:
                self.device.setCurrentIndex(i)
        form.addRow("مايك الإدخال", self.device)

        self.mic_level = QProgressBar()
        self.mic_level.setRange(0, 100)
        self.mic_level.setTextVisible(False)
        self.mic_level.setFixedHeight(14)
        form.addRow("مستوى الصوت", self.mic_level)
        btn = QPushButton("اختبار 3 ثواني")
        btn.clicked.connect(self._test_mic)
        form.addRow("", btn)
        return w

    # -- actions ------------------------------------------------------------
    def _refresh_tts_status(self):
        engine = self.tts_engine.currentData()
        if engine == "egyptian":
            ok, msg = tts.EgyptianTTS.ready()
        elif engine == "chatterbox":
            ok, msg = tts.ChatterboxTTS.ready()
        else:
            ok, msg = False, "الصوت متوقف"
        self.tts_status.setText("✓ جاهز" if ok else msg)

    def _install_llama_model(self):
        engine = self.tts_engine.currentData()
        if engine not in ("egyptian", "chatterbox"):
            return
        installer = tts.install_egyptian if engine == "egyptian" else tts.install_chatterbox
        size = "~3.6GB" if engine == "egyptian" else "~1.1GB"
        self.btn_cb.setEnabled(False)
        self.tts_status.setText(f"بيحمّل المودل ({size})…")

        def job(progress):
            installer(progress)

        task = _DownloadTask(job)
        self._tasks.add(task)
        task.signals.done.connect(lambda ok, err: (self._tasks.discard(task),
                                                   self.btn_cb.setEnabled(True),
                                                   self.tts_status.setText("✓ اتحمّل" if ok else f"فشل: {err[:100]}"),
                                                   self._refresh_tts_status()))
        QThreadPool.globalInstance().start(task)

    def _install_llama(self):
        self.btn_llama.setEnabled(False)
        self.tts_status.setText("بيحمّل محرك llama-tts…")

        def job(progress):
            tts.install_llama_tts(progress)

        task = _DownloadTask(job)
        self._tasks.add(task)
        task.signals.done.connect(lambda ok, err: (self._tasks.discard(task),
                                                   self.btn_llama.setEnabled(True),
                                                   self.tts_status.setText("✓ اتحمّل" if ok else f"فشل: {err[:100]}"),
                                                   self._refresh_tts_status()))
        QThreadPool.globalInstance().start(task)

    def _test_tts(self):
        engine = self.tts_engine.currentData()
        sample = "أهلاً بيك! ده اختبار للصوت العربي والإنجليزي together."
        if engine in ("egyptian", "chatterbox"):
            cls = tts.EgyptianTTS if engine == "egyptian" else tts.ChatterboxTTS
            cls(threads=max(4, min(16, self.s.threads or 12)),
                speaker_wav=self.speaker_edit.text(),
                speaker_text=self.speaker_text.text(),
                speed=self.speed.value(), pitch=self.pitch.value(),
                voice_desc=self.voice_desc.text().strip()).speak(sample)

    def _test_mic(self):
        try:
            from ..audio import Recorder
            rec = Recorder(self.s.sample_rate, self.device.currentData())
            rec.start()
        except Exception as e:  # noqa: BLE001
            self.mic_level.setFormat(str(e))
            return
        ticks = {"n": 0}

        def tick():
            ticks["n"] += 1
            self.mic_level.setValue(int(min(100, rec.level * 700)))
            if ticks["n"] >= 30:
                rec.cancel()
                timer.stop()

        timer = QTimer(self)
        timer.timeout.connect(tick)
        timer.start(100)

    # -- result -------------------------------------------------------------
    def result_settings(self) -> Settings:
        self.s.hotkey = self.hotkey.currentText().strip().lower()
        self.s.hold_ms = self.hold.value()
        self.s.language = self.lang.currentData()
        self.s.auto_paste = self.auto_paste.isChecked()
        self.s.auto_stop_silence = self.auto_stop.isChecked()
        self.s.silence_ms = self.silence.value()
        self.s.play_beep = self.beep.isChecked()
        self.s.overlay = self.overlay.isChecked()
        self.s.threads = self.threads.value()
        self.s.backend = self.backend.currentData()
        self.s.tts_engine = self.tts_engine.currentData()
        self.s.tts_speed = self.speed.value()
        self.s.tts_pitch = self.pitch.value()
        self.s.tts_voice_desc = self.voice_desc.text().strip()
        self.s.tts_prewarm = self.prewarm.isChecked()
        self.s.tts_speaker_wav = self.speaker_edit.text().strip()
        self.s.tts_speaker_text = self.speaker_text.text().strip()
        self.s.input_device = self.device.currentData()
        return self.s
