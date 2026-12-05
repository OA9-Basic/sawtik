"""Dark theme (QSS) shared by all windows."""
from pathlib import Path

ACCENT = "#2dd4bf"
ACCENT_DIM = "#14b8a6"
BG = "#0f1216"
CARD = "#161b22"
CARD2 = "#1c232d"
TEXT = "#e6edf3"
MUTED = "#8b98a5"
DANGER = "#f87171"
WARN = "#fbbf24"

_ASSETS = (Path(__file__).parent / "assets").as_posix()

QSS = f"""
* {{ font-family: "Segoe UI", "Segoe UI Variable", Tahoma, sans-serif; font-size: 10.5pt; color: {TEXT}; }}
QMainWindow, QDialog {{ background: {BG}; }}
QWidget#card {{ background: {CARD}; border: 1px solid #232b36; border-radius: 14px; }}
QLabel#title {{ font-size: 20pt; font-weight: 700; }}
QLabel#subtitle {{ color: {MUTED}; font-size: 9.5pt; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#pill {{ background: {CARD2}; border-radius: 9px; padding: 3px 10px; color: {MUTED}; font-size: 9pt; }}
QLabel#hint {{ color: {MUTED}; font-size: 9pt; }}
QPlainTextEdit, QTextEdit {{
    background: {CARD2}; border: 1px solid #2a3441; border-radius: 12px;
    padding: 12px; font-size: 13pt; selection-background-color: {ACCENT_DIM};
}}
QPlainTextEdit:focus, QTextEdit:focus {{ border: 1px solid {ACCENT_DIM}; }}
QPushButton {{
    background: {CARD2}; border: 1px solid #2a3441; border-radius: 10px;
    padding: 9px 16px; font-weight: 600;
}}
QPushButton:hover {{ background: #232c38; border-color: #3a4757; }}
QPushButton:pressed {{ background: #1a222c; }}
QPushButton#primary {{ background: {ACCENT_DIM}; color: #06231f; border: none; }}
QPushButton#primary:hover {{ background: {ACCENT}; }}
QPushButton#danger {{ background: #3a1d1d; color: #fca5a5; border-color: #5b2a2a; }}
QPushButton#ghost {{ background: transparent; border: 1px solid transparent; color: {MUTED}; }}
QPushButton#ghost:hover {{ color: {TEXT}; border-color: #2a3441; }}
QListWidget {{ background: {CARD}; border: 1px solid #232b36; border-radius: 12px; padding: 4px; }}
QListWidget::item {{ padding: 8px; border-radius: 8px; }}
QListWidget::item:selected {{ background: #22303a; }}
QListWidget::item:hover {{ background: #1b232c; }}
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{
    background: {CARD2}; border: 1px solid #2a3441; border-radius: 8px;
    padding: 5px 10px; min-height: 24px;
}}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right;
    width: 22px; border: none; background: transparent; }}
QComboBox::down-arrow {{ image: url({_ASSETS}/chevron_down.svg); width: 11px; height: 11px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-origin: border; subcontrol-position: top right;
    width: 18px; border: none; background: transparent; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-origin: border; subcontrol-position: bottom right;
    width: 18px; border: none; background: transparent; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({_ASSETS}/chevron_up.svg); width: 9px; height: 9px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({_ASSETS}/chevron_down.svg); width: 9px; height: 9px; }}
QComboBox QAbstractItemView {{ background: {CARD2}; selection-background-color: #22303a; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid #3a4757; background: {CARD2}; }}
QCheckBox::indicator:checked {{ background: {ACCENT_DIM}; border-color: {ACCENT}; image: url({_ASSETS}/check.svg); }}
QTabWidget::pane {{ border: 1px solid #232b36; border-radius: 12px; background: {CARD}; }}
QTabBar::tab {{ background: transparent; padding: 8px 16px; color: {MUTED}; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
QProgressBar {{ background: {CARD2}; border: none; border-radius: 6px; height: 8px; text-align: center; font-size: 8pt; color: {MUTED}; }}
QProgressBar::chunk {{ background: {ACCENT_DIM}; border-radius: 6px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #2f3a47; border-radius: 5px; min-height: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QMenu {{ background: {CARD2}; border: 1px solid #2a3441; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 22px; border-radius: 6px; }}
QMenu::item:selected {{ background: #22303a; }}
QToolTip {{ background: {CARD2}; color: {TEXT}; border: 1px solid #2a3441; padding: 5px; }}
"""
