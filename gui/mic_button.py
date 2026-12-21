"""Square outlined mic button. Inverts to solid white while a session runs."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QWidget

from gui.theme import BLACK, GRAY_LO, WHITE


class MicButton(QAbstractButton):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(64, 64)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("TALK  [SPACE]")
        self._active = False

    def set_active(self, active: bool) -> None:
        self._active = active
        self.setToolTip("STOP  [SPACE]" if active else "TALK  [SPACE]")
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(64, 64)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        w, h = self.width(), self.height()
        fg = BLACK if self._active else WHITE
        p.fillRect(self.rect(), WHITE if self._active else BLACK)
        border = WHITE if (self._active or self.underMouse()) else GRAY_LO
        p.setPen(QPen(border, 1))
        p.drawRect(0, 0, w - 1, h - 1)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._active:    # stop square
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fg)
            p.drawRect(QRectF(w / 2 - 8, h / 2 - 8, 16, 16))
        else:               # microphone glyph
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fg)
            p.drawRoundedRect(QRectF(w / 2 - 5, h / 2 - 15, 10, 19), 5, 5)
            pen = QPen(fg, 2)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(w / 2 - 10, h / 2 - 9, 20, 20), 180 * 16, 180 * 16)
            p.drawLine(QPointF(w / 2, h / 2 + 11), QPointF(w / 2, h / 2 + 16))
            p.drawLine(QPointF(w / 2 - 5, h / 2 + 16), QPointF(w / 2 + 5, h / 2 + 16))
        p.end()
