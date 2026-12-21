"""The status visual: an equalizer built from the logo's rounded bars."""
from __future__ import annotations

import math
import random

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QWidget

import levels
from core.events import Status
from gui.animator import Animator
from gui.glitch import Glitch
from gui.theme import BLACK, gray

BARS = 21


def envelope(i: int, n: int = BARS) -> float:
    """Taller in the middle like the logo's silhouette."""
    c = (n - 1) / 2
    return 0.28 + 0.72 * (0.5 + 0.5 * math.cos(math.pi * (i - c) / (c + 1.2)))


def idle_height(i: int, t: float = 0.0) -> float:
    return 0.10 + 0.05 * math.sin(t * 0.9 + i * 0.35)


def paint_bars(p: QPainter, w: float, h: float, heights: list[float],
               lums: list[float], count: int | None = None) -> None:
    """Draw pill bars centred vertically. Shared with the boot screen."""
    n = len(heights)
    total_w = min(w, 420.0)
    slot = total_w / n
    bw = slot * 0.62
    x0 = (w - total_w) / 2 + (slot - bw) / 2
    max_h = h * 0.92
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(n if count is None else min(count, n)):
        bh = max(bw, heights[i] * max_h)
        p.setBrush(gray(lums[i]))
        p.drawRoundedRect(QRectF(x0 + i * slot, (h - bh) / 2, bw, bh),
                          bw / 2, bw / 2)


class Equalizer(QWidget):
    def __init__(self, animator: Animator) -> None:
        super().__init__()
        self.setMinimumHeight(150)
        self._animator = animator
        self._status = Status.LOADING
        self._h = [idle_height(i) for i in range(BARS)]
        self._lum = [0.3] * BARS
        self._phase = [random.uniform(0, 6.28) for _ in range(BARS)]
        self._level = 0.0
        self._t = 0.0
        self._glitch = Glitch()
        animator.tick.connect(self._on_tick)

    def set_status(self, status: Status) -> None:
        if status != self._status:
            self._status = status
            self._glitch.trigger()
            self._animator.boost(0.25)

    def flash(self) -> None:
        self._glitch.trigger()
        self._animator.boost(0.25)

    # ---- animation ------------------------------------------------------
    def _targets(self, i: int) -> tuple[float, float]:
        s, t = self._status, self._t
        if s == Status.IDLE:
            breath = 0.5 + 0.5 * math.sin(t * 0.9)
            return idle_height(i, t), 0.20 + 0.14 * breath
        if s == Status.LOADING:
            pos = (t / 2.6 % 1.0) * (BARS + 4) - 2
            a = max(0.0, 1 - abs(i - pos) / 3)
            return 0.10 + 0.30 * a * a, 0.22 + 0.30 * a
        if s == Status.THINKING:
            pos = (t / 1.3 % 1.0) * (BARS + 4) - 2     # scans left to right
            a = max(0.0, 1 - abs(i - pos) / 3)
            return 0.12 + 0.78 * a ** 1.5, 0.30 + 0.70 * a
        # LISTENING (mic level) and SPEAKING (output level)
        lvl = self._level
        wob = 0.55 + 0.45 * abs(math.sin(t * 9 + self._phase[i]))
        return 0.08 + 0.92 * lvl * envelope(i) * wob, 0.45 + 0.55 * min(1.0, lvl * 1.3)

    def _on_tick(self, dt: float) -> None:
        if not self.isVisible():
            return
        self._t += dt
        if self._status in (Status.LISTENING, Status.SPEAKING):
            raw = (levels.mic if self._status == Status.LISTENING
                   else levels.output).get()
            k = 0.7 if raw > self._level else 0.22   # fast attack, slower decay
            self._level += (raw - self._level) * (1 - (1 - k) ** (dt * 30))
        else:
            self._level *= 0.8
        rise, fall = 1 - math.exp(-dt * 16), 1 - math.exp(-dt * 7)
        for i in range(BARS):
            th, tl = self._targets(i)
            self._h[i] += (th - self._h[i]) * (rise if th > self._h[i] else fall)
            self._lum[i] += (tl - self._lum[i]) * (1 - math.exp(-dt * 8))
        self._glitch.advance(dt)
        self.update()

    # ---- painting -------------------------------------------------------
    def _paint_content(self, p: QPainter) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_bars(p, self.width(), self.height(), self._h, self._lum)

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
