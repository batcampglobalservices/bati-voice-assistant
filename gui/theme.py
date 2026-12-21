"""Strictly black and white: flat, 1px lines, monospace, uppercase labels."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QFont

from core.events import Status

ASSETS = Path(__file__).resolve().parent.parent / "assets"

BLACK = QColor(0, 0, 0)
WHITE = QColor(255, 255, 255)
GRAY_HI = QColor(214, 214, 214)   # body text
GRAY = QColor(138, 138, 138)      # secondary text
GRAY_LO = QColor(74, 74, 74)      # borders, dim
GRAY_DIM = QColor(36, 36, 36)

FONT_FAMILIES = ["JetBrains Mono", "IBM Plex Mono", "Ubuntu Sans Mono",
                 "DejaVu Sans Mono", "monospace"]

STATUS_TEXT: dict[Status, str] = {
    Status.LOADING: "INITIALIZING",
    Status.IDLE: "STANDBY",
    Status.LISTENING: "LISTENING",
    Status.THINKING: "PROCESSING",
    Status.SPEAKING: "SPEAKING",
}


def mono(pixel_size: int, bold: bool = False, spacing: float = 0.0) -> QFont:
    f = QFont()
    f.setFamilies(FONT_FAMILIES)
    f.setStyleHint(QFont.StyleHint.Monospace)
    f.setPixelSize(pixel_size)
    f.setBold(bold)
    f.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
    if spacing:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return f


def gray(v: float) -> QColor:
    """Gray level 0..1."""
    n = max(0, min(255, int(v * 255)))
    return QColor(n, n, n)


STYLESHEET = """
QWidget { background: #000; color: #d6d6d6; }
QToolTip { background: #000; color: #fff; border: 1px solid #4a4a4a;
           padding: 3px 6px; }
QMenu { background: #000; border: 1px solid #4a4a4a; padding: 2px; }
QMenu::item { padding: 5px 16px; }
QMenu::item:selected { background: #fff; color: #000; }
QMenu::separator { height: 1px; background: #4a4a4a; margin: 3px 0; }
QScrollArea { border: none; }
QScrollBar:vertical { background: #000; width: 6px; margin: 0; }
QScrollBar::handle:vertical { background: #4a4a4a; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: #000; }
"""
