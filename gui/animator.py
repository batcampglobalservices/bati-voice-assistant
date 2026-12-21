"""One shared animation clock for the whole UI.

* a single QTimer drives every animation (no per-widget timers)
* capped at 30 fps; drops to 15 fps when nothing fast is happening
* stops completely while the window is hidden or minimized
"""
from __future__ import annotations

import time

from PySide6.QtCore import QObject, QTimer, Qt, Signal

FAST_MS = 33   # ~30 fps (the cap)
SLOW_MS = 100  # 10 fps for calm idle breathing (it moves very slowly)


class Animator(QObject):
    tick = Signal(float)   # seconds since the previous tick

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._timer.setInterval(SLOW_MS)
        self._timer.timeout.connect(self._on_timer)
        self._last = time.monotonic()
        self._busy_until = 0.0
        self._fast = False
        self._owners: set[str] = set()   # surfaces that currently need frames

    def set_active(self, active: bool, owner: str = "window") -> None:
        """Each surface (main window, pet) says whether it is on screen.

        The timer runs while any surface wants frames; with none visible it
        stops completely and CPU use drops to 0.
        """
        was_running = bool(self._owners)
        if active:
            self._owners.add(owner)
        else:
            self._owners.discard(owner)
        running = bool(self._owners)
        if running == was_running:
            return
        if running:
            self._last = time.monotonic()
            self._timer.start()
        else:
            self._timer.stop()

    def set_fast(self, fast: bool) -> None:
        self._fast = fast

    def boost(self, seconds: float) -> None:
        """Run at full rate for a while (glitch, typing, boot...)."""
        self._busy_until = max(self._busy_until, time.monotonic() + seconds)

    def _on_timer(self) -> None:
        now = time.monotonic()
        dt = min(now - self._last, 0.1)
        self._last = now
        self.tick.emit(dt)
        want = FAST_MS if (self._fast or now < self._busy_until) else SLOW_MS
        if want != self._timer.interval():
            self._timer.setInterval(want)
