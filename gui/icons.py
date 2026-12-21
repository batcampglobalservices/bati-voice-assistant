"""App, window and tray icons, all from the traced logo."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap

from gui.logo import logo_rect, renderer
from gui.theme import ASSETS


def app_icon() -> QIcon:
    """Window/launcher icon: white logo on a black tile."""
    return QIcon(str(ASSETS / "bati.svg"))


def tray_icon(size: int = 64) -> QIcon:
    """White logo on transparent, readable on a dark panel."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer().render(p, logo_rect(size, size, size * 0.98, size * 0.98,
                                   size / 2, size / 2))
    p.end()
    return QIcon(pm)
