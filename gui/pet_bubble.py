"""Speech bubble for the pet: which replies it shows, and how it is drawn.

Only short replies get a bubble; a long answer would be a wall of text next
to a desktop pet, and the transcript window already shows it.
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPainterPath, QPen

from core.events import Role
from gui.theme import BLACK, WHITE

MAX_CHARS = 120          # longer replies get no bubble
MAX_LINES = 4
PAD = 8.0
TAIL = 9.0


class BubbleText:
    """Follows Bati's replies and decides what the bubble should say.

    ``text`` is the string to show, or None when there should be no bubble.
    """

    def __init__(self, max_chars: int = MAX_CHARS) -> None:
        self._max = max_chars
        self._reply = ""
        self._too_long = False
        self.text: str | None = None

    def on_message(self, role: Role, text: str, append: bool = False,
                   replace: bool = False) -> None:
        if role == "user":                    # a new turn: the old bubble goes
            self._reply, self._too_long, self.text = "", False, None
            return
        if role != "bati":                    # system notes never reach the pet
            return
        if replace:
            self._reply = text
        elif append and self._reply:
            self._reply = f"{self._reply} {text}"
        else:
            self._reply, self._too_long = text, False
        if len(self._reply) > self._max:
            self._too_long = True             # stays hidden until the next reply
        self.text = None if self._too_long or not self._reply.strip() else self._reply

    def clear(self) -> None:
        self._reply, self._too_long, self.text = "", False, None


def bubble_size(text: str, font: QFont, max_width: float) -> tuple[float, float]:
    """Width and height of the bubble body for this text."""
    fm = QFontMetrics(font)
    flags = int(Qt.TextFlag.TextWordWrap)
    rect = fm.boundingRect(0, 0, int(max_width - 2 * PAD), 10_000, flags, text)
    lines = min(MAX_LINES, max(1, round(rect.height() / fm.lineSpacing())))
    w = min(max_width, rect.width() + 2 * PAD + 2)
    return w, lines * fm.lineSpacing() + 2 * PAD


def paint_bubble(p: QPainter, text: str, font: QFont, anchor_x: float,
                 bottom_y: float, max_width: float, bounds_w: float) -> QRectF:
    """Draw a flat black bubble with a 1px white border; returns its rect.

    The body sits above bottom_y with a tail pointing down at anchor_x.
    """
    font = QFont(font)
    font.setStyleStrategy(QFont.StyleStrategy.NoSubpixelAntialias)   # no colour fringes
    w, h = bubble_size(text, font, max_width)
    x = min(max(2.0, anchor_x - w / 2), bounds_w - w - 2.0)
    body = QRectF(x, bottom_y - TAIL - h, w, h)
    tail_x = min(max(anchor_x, body.left() + 10), body.right() - 10)

    path = QPainterPath()
    path.addRoundedRect(body, 2, 2)
    tail = QPainterPath()
    tail.moveTo(tail_x - 6, body.bottom())
    tail.lineTo(tail_x, body.bottom() + TAIL)
    tail.lineTo(tail_x + 6, body.bottom())
    tail.closeSubpath()
    path = path.united(tail)

    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(WHITE, 1.0))
    p.setBrush(BLACK)
    p.drawPath(path)
    p.setPen(WHITE)
    p.setFont(font)
    p.drawText(body.adjusted(PAD, PAD, -PAD, -PAD),
               int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
                   | Qt.AlignmentFlag.AlignTop), text)
    p.restore()
    return body.adjusted(-1, -1, 1, TAIL + 1)
