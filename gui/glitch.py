"""~150 ms horizontal-slice glitch, done with plain QPainter slicing."""
from __future__ import annotations

import random

from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QPainter, QPixmap

DURATION = 0.15


class Glitch:
    def __init__(self) -> None:
        self.left = 0.0

    @property
    def active(self) -> bool:
        return self.left > 0

    def trigger(self) -> None:
        self.left = DURATION

    def advance(self, dt: float) -> None:
        self.left = max(0.0, self.left - dt)

    def intensity(self) -> float:
        return self.left / DURATION

    def composite(self, p: QPainter, pm: QPixmap, w: int, h: int) -> None:
        """Draw pm onto p as randomly shifted horizontal strips."""
        dpr = pm.devicePixelRatio()
        k = self.intensity()
        y = 0
        while y < h:
            sh = random.randint(max(2, h // 12), max(3, h // 4))
            dx = 0
            if random.random() < 0.55:
                dx = int(random.choice((-1, 1)) * random.randint(3, 4 + int(20 * k)))
            src = QRect(0, int(y * dpr), int(w * dpr), int(min(sh, h - y) * dpr))
            p.drawPixmap(dx, y, pm, src.x(), src.y(), src.width(), src.height())
            y += sh
        p.setPen(QColor(255, 255, 255, 200))
        for _ in range(random.randint(1, 2)):   # thin scan flashes
            yy = random.randint(0, max(0, h - 1))
            p.drawLine(0, yy, w, yy)
