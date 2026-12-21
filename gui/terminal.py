"""Terminal-style transcript: "YOU >" / "BATI >" lines.

* Bati's text types out in step with the speech (typewriter)
* what you said resolves out of random characters (decode)
* a blinking block cursor shows while Bati is processing
Everything is painted with QPainter into one widget; only the visible lines
are drawn, and nothing repaints unless something is actually animating.
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QFontMetrics, QPainter
from PySide6.QtWidgets import QScrollArea, QWidget

from core.events import Role, Status
from gui.animator import Animator
from gui.theme import BLACK, GRAY, GRAY_HI, GRAY_LO, WHITE, mono

PREFIX = {"user": "YOU >", "bati": "BATI >", "system": "SYS >"}
INDENT = 7                 # characters reserved for the prefix
MARGIN = 12
DEFAULT_CPS = 16.0         # typing speed when the audio length is unknown
DECODE_GLYPHS = "01#$%&*+=<>?/\\|[]{}ABCDEF"
BLINK = 0.5


def wrap_spans(text: str, cols: int) -> list[tuple[int, int]]:
    """Greedy word wrap returning (start, end) indexes into text."""
    cols = max(8, cols)
    spans: list[tuple[int, int]] = []
    i, n = 0, len(text)
    while i < n:
        j = min(i + cols, n)
        if j < n:
            k = text.rfind(" ", i, j + 1)
            if k > i:
                j = k
        spans.append((i, j))
        i = j
        while i < n and text[i] == " ":
            i += 1
    return spans or [(0, 0)]


@dataclass
class Entry:
    role: Role
    text: str
    shown: float = 0.0           # chars revealed (typewriter / decode progress)
    rate: float = DEFAULT_CPS    # chars per second
    spans: list[tuple[int, int]] = field(default_factory=list)

    @property
    def animating(self) -> bool:
        return self.shown < len(self.text)

    @property
    def decode(self) -> bool:
        return self.role == "user"


class _Canvas(QWidget):
    def __init__(self, owner: "TerminalView") -> None:
        super().__init__()
        self._o = owner

    def paintEvent(self, event) -> None:  # noqa: N802
        self._o.paint(self, event.rect())


class TerminalView(QScrollArea):
    def __init__(self, animator: Animator) -> None:
        super().__init__()
        self._animator = animator
        self._font = mono(13)
        self._bold = mono(13, bold=True)
        fm = QFontMetrics(self._font)
        self._cw = max(1, fm.horizontalAdvance("M"))
        self._lh = fm.height() + 4
        self._ascent = fm.ascent() + 2
        self._entries: list[Entry] = []
        self._status = Status.IDLE
        self._blink_t = 0.0
        self._cols = 40
        self._cursor_rect: QRect | None = None
        self._canvas = _Canvas(self)
        self.setWidget(self._canvas)
        self.setWidgetResizable(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self._stick = True
        self.verticalScrollBar().valueChanged.connect(self._remember_scroll)
        animator.tick.connect(self._on_tick)
        self._relayout()

    # ---- public API -----------------------------------------------------
    def set_status(self, status: Status) -> None:
        self._status = status
        self._blink_t = 0.0
        self._canvas.update()
        self._relayout()

    def add(self, role: Role, text: str, append: bool = False,
            replace: bool = False, seconds: float = 0.0) -> None:
        last = self._entries[-1] if self._entries else None
        if replace and last and last.role == role:
            last.text = text
            last.shown = float(len(text))        # cut-off text is already said
        elif append and last and last.role == role:
            last.text = f"{last.text} {text}"
            self._set_rate(last, len(text) + 1, seconds)
        else:
            entry = Entry(role, text)
            if role == "system":
                entry.shown = float(len(text))   # no effect on system notes
            else:
                self._set_rate(entry, len(text), seconds)
            self._entries.append(entry)
        self._animator.boost(2.0)
        self._relayout()

    # ---- internals ------------------------------------------------------
    def _set_rate(self, entry: Entry, new_chars: int, seconds: float) -> None:
        if entry.decode:
            entry.rate = max(40.0, len(entry.text) / min(1.0, 0.25 + 0.03 * len(entry.text)))
        elif seconds > 0.2:        # finish typing roughly as the audio ends
            remaining = len(entry.text) - entry.shown
            entry.rate = min(70.0, max(8.0, remaining / seconds))
        else:
            entry.rate = DEFAULT_CPS

    def _remember_scroll(self, value: int) -> None:
        bar = self.verticalScrollBar()
        self._stick = value >= bar.maximum() - 4

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._relayout()

    def _prompt_visible(self) -> bool:
        if self._status != Status.THINKING:
            return False
        last = self._entries[-1] if self._entries else None
        return not (last and last.role == "bati" and last.animating)

    def _relayout(self) -> None:
        width = self.viewport().width()
        self._cols = max(8, (width - 2 * MARGIN) // self._cw - INDENT)
        lines = 0
        for e in self._entries:
            e.spans = wrap_spans(e.text, self._cols)
            lines += len(e.spans)
        if self._prompt_visible():
            lines += 1
        height = max(self.viewport().height(), lines * self._lh + 2 * MARGIN)
        self._canvas.setFixedSize(width, height)
        if self._stick:
            bar = self.verticalScrollBar()
            bar.setValue(bar.maximum())
        self._canvas.update()

    def _on_tick(self, dt: float) -> None:
        if not self.isVisible():
            return
        typing = False
        for e in self._entries:
            if e.animating:
                typing = True
                e.shown = min(float(len(e.text)), e.shown + e.rate * dt)
        if typing:
            self._canvas.update()           # typewriter / decode: redraw lines
        if typing or self._status == Status.THINKING:
            before = int(self._blink_t / BLINK) % 2
            self._blink_t += dt
            if not typing and int(self._blink_t / BLINK) % 2 != before:
                # only the cursor changed: repaint just its small rectangle
                r = self._cursor_rect
                self._canvas.update(r) if r else self._canvas.update()
            if typing and self._stick:
                bar = self.verticalScrollBar()
                bar.setValue(bar.maximum())

    def paint(self, w: QWidget, rect: QRect) -> None:
        p = QPainter(w)
        p.fillRect(rect, BLACK)
        p.setFont(self._font)
        cw, lh, asc = self._cw, self._lh, self._ascent
        x_text = MARGIN + INDENT * cw
        y = MARGIN
        cursor_at: tuple[int, int] | None = None
        blink_on = int(self._blink_t / BLINK) % 2 == 0

        for e in self._entries:
            n_lines = len(e.spans)
            if y + n_lines * lh < rect.top() or y > rect.bottom():
                y += n_lines * lh
                continue
            shown = int(e.shown)
            p.setFont(self._bold)
            p.setPen(GRAY if e.role == "system" else WHITE)
            p.drawText(MARGIN, y + asc, PREFIX[e.role])
            p.setFont(self._font)
            for (s, t) in e.spans:
                decoding = e.decode and e.animating
                if (y + lh >= rect.top() and y <= rect.bottom()
                        and (shown > s or decoding)):
                    upto = t if decoding else min(t, shown)
                    self._draw_line(p, e, s, upto, x_text, y + asc)
                    if e.animating and shown <= t and e.role == "bati":
                        cursor_at = (x_text + (upto - s) * cw, y)
                y += lh
        if self._prompt_visible():
            p.setFont(self._bold)
            p.setPen(WHITE)
            p.drawText(MARGIN, y + asc, PREFIX["bati"])
            cursor_at = (x_text, y)
        self._cursor_rect = (QRect(cursor_at[0], cursor_at[1], cw, lh)
                             if cursor_at else None)
        if cursor_at and blink_on:
            p.fillRect(cursor_at[0], cursor_at[1] + 3, cw - 1, lh - 6, WHITE)
        p.end()

    def _draw_line(self, p: QPainter, e: Entry, s: int, upto: int,
                   x: int, baseline: int) -> None:
        text = e.text[s:upto]
        if e.role == "system":
            p.setPen(GRAY)
            p.drawText(x, baseline, text)
            return
        if e.decode and e.animating:
            # decoded prefix in white, the rest still random characters
            done = max(0, min(len(text), int(e.shown) - s))
            p.setPen(GRAY_HI)
            p.drawText(x, baseline, text[:done])
            noise = "".join(" " if c == " " else random.choice(DECODE_GLYPHS)
                            for c in text[done:])
            p.setPen(GRAY_LO)
            p.drawText(x + done * self._cw, baseline, noise)
            return
        p.setPen(GRAY_HI if e.role == "user" else WHITE)
        p.drawText(x, baseline, text)
