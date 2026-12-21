"""The traced logo as a widget (header) and a drawing helper (boot screen)."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget

from gui.theme import ASSETS, BLACK

_RENDERER = None


def renderer() -> QSvgRenderer:
    global _RENDERER
    if _RENDERER is None:
        _RENDERER = QSvgRenderer(str(ASSETS / "logo.svg"))
    return _RENDERER


def logo_rect(width: float, height: float, max_w: float, max_h: float,
              cx: float, cy: float) -> QRectF:
    """Largest logo rect (keeping aspect) that fits in max_w x max_h at (cx, cy)."""
    size = renderer().defaultSize()
    scale = min(max_w / size.width(), max_h / size.height())
    w, h = size.width() * scale, size.height() * scale
    return QRectF(cx - w / 2, cy - h / 2, w, h)


class LogoWidget(QWidget):
    def __init__(self, height: int = 22) -> None:
        super().__init__()
        size = renderer().defaultSize()
        self.setFixedSize(int(height * size.width() / size.height()), height)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), BLACK)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer().render(p, QRectF(self.rect()))
        p.end()
