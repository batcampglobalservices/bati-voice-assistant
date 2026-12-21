"""Boot sequence: logo draws in, bars rise one by one, "BATI // ONLINE" types."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget

from gui.animator import Animator
from gui.equalizer import BARS, envelope, idle_height, paint_bars
from gui.logo import logo_rect, renderer
from gui.theme import BLACK, GRAY, WHITE, mono

LOGO_S = 1.0          # logo wipes in over this long
BAR_START = 1.0
BAR_STEP = 0.045      # delay between bars
BAR_RISE = 0.35
TEXT_START = BAR_START + BARS * BAR_STEP + 0.2
TEXT = "BATI // ONLINE"
TEXT_CPS = 20.0
HOLD = 0.5


class BootScreen(QWidget):
    finished = Signal()

    def __init__(self, animator: Animator) -> None:
        super().__init__()
        self._animator = animator
        self._t = 0.0
        self._done = False
        self._font = mono(16, bold=True, spacing=6)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        animator.tick.connect(self._on_tick)

    def start(self) -> None:
        self._t = 0.0
        self._done = False
        self._animator.boost(TEXT_START + len(TEXT) / TEXT_CPS + HOLD + 0.5)
        self.update()

    def skip(self) -> None:
        if not self._done:
            self._done = True
            self.finished.emit()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.skip()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        self.skip()

    def _on_tick(self, dt: float) -> None:
        if self._done or not self.isVisible():
            return
        self._t += dt
        if self._t > TEXT_START + len(TEXT) / TEXT_CPS + HOLD:
            self.skip()
            return
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), BLACK)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, t = self.width(), self.height(), self._t

        # 1. logo draws in with a left-to-right scan line
        r = logo_rect(w, h, w * 0.66, h * 0.28, w / 2, h * 0.34)
        frac = min(1.0, t / LOGO_S)
        p.save()
        p.setClipRect(QRectF(r.left(), r.top() - 4, r.width() * frac, r.height() + 8))
        renderer().render(p, r)
        p.restore()
        if frac < 1.0:
            x = r.left() + r.width() * frac
            p.setPen(WHITE)
            p.drawLine(int(x), int(r.top() - 6), int(x), int(r.bottom() + 6))

        # 2. equalizer bars rise one at a time
        heights, lums = [], []
        for i in range(BARS):
            k = min(1.0, max(0.0, (t - BAR_START - i * BAR_STEP) / BAR_RISE))
            k = 1 - (1 - k) ** 3
            heights.append(k * (0.25 + 0.6 * envelope(i)))
            lums.append(0.25 + 0.75 * k)
        bars_h = h * 0.16
        p.save()
        p.translate(0, h * 0.56)
        paint_bars(p, w, bars_h, heights, lums)
        p.restore()

        # 3. status text types out
        if t >= TEXT_START:
            n = min(len(TEXT), int((t - TEXT_START) * TEXT_CPS) + 1)
            shown = TEXT[:n]
            blink = int(t * 2) % 2 == 0 or n < len(TEXT)
            p.setFont(self._font)
            p.setPen(WHITE)
            rect = QRectF(0, h * 0.70, w, 30)
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter,
                       shown + ("_" if blink else " "))
        p.setPen(GRAY)
        p.setFont(mono(10, spacing=3))
        p.drawText(QRectF(0, h - 34, w, 20), Qt.AlignmentFlag.AlignCenter,
                   "CLICK TO SKIP")
        p.end()
