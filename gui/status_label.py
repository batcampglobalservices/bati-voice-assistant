"""Big uppercase letter-spaced status text; scrambles briefly on change."""
from __future__ import annotations

import random

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from core.events import Status
from gui.animator import Animator
from gui.glitch import Glitch
from gui.theme import BLACK, GRAY, GRAY_LO, STATUS_TEXT, WHITE, mono

_GLYPHS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789#/\\<>[]"


class StatusLabel(QWidget):
    def __init__(self, animator: Animator) -> None:
        super().__init__()
        self.setFixedHeight(54)
        self._animator = animator
        self._status = Status.LOADING
        self._glitch = Glitch()
        self._big = mono(20, bold=True, spacing=5)
        self._small = mono(10, spacing=3)
        animator.tick.connect(self._on_tick)

    def set_status(self, status: Status) -> None:
        if status != self._status:
            self._status = status
            self._glitch.trigger()
            self._animator.boost(0.25)
            self.update()

    def _on_tick(self, dt: float) -> None:
        if self._glitch.active and self.isVisible():
            self._glitch.advance(dt)
            self.update()

    def _text(self) -> str:
        text = STATUS_TEXT[self._status]
        if not self._glitch.active:
            return text
        resolved = int(len(text) * (1 - self._glitch.intensity()))
        return "".join(c if i < resolved else random.choice(_GLYPHS)
                       for i, c in enumerate(text))

    def _paint_content(self, p: QPainter) -> None:
        w = self.width()
        p.setFont(self._small)
        p.setPen(GRAY)
        p.drawText(0, 0, w, 16, Qt.AlignmentFlag.AlignCenter, "// STATUS")
        p.setFont(self._big)
        p.setPen(WHITE)
        p.drawText(0, 16, w, 32, Qt.AlignmentFlag.AlignCenter, self._text())
        p.setPen(GRAY_LO)
        p.drawLine(w // 2 - 24, self.height() - 3, w // 2 + 24, self.height() - 3)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), BLACK)
        if self._glitch.active:
            pm = QPixmap(self.size() * self.devicePixelRatio())
            pm.setDevicePixelRatio(self.devicePixelRatio())
            pm.fill(BLACK)
            q = QPainter(pm)
            self._paint_content(q)
            q.end()
            self._glitch.composite(p, pm, self.width(), self.height())
        else:
            self._paint_content(p)
        p.end()
