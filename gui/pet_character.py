"""The pet's body: state-driven animation maths and QPainter drawing.

No widgets and no globals here. The window feeds in the status and the audio
levels, so the whole thing is testable without a display.

The character is a flat white bat with a black outline (readable on any
desktop background) and a row of equalizer bars on its belly, echoing the
logo. Everything is drawn from a few QPainterPaths on a 160x160 canvas.
"""
from __future__ import annotations

import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

from core.events import Status

CANVAS = 160.0                      # logical drawing size, scaled to fit
_WHITE = QColor(255, 255, 255)
_BLACK = QColor(0, 0, 0)
_OUTLINE = 2.4
_BELLY_BARS = 5


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _approach(value: float, target: float, rate: float, dt: float) -> float:
    """Exponential smoothing; frame-rate independent."""
    return value + (target - value) * (1.0 - math.exp(-rate * dt))


class PetCharacter:
    """Animation state for one pet. Call advance() each tick, then paint()."""

    def __init__(self, seed: int | None = None) -> None:
        self._rng = random.Random(seed)
        self.status = Status.LOADING
        self.t = 0.0
        # smoothed pose parameters, all 0..1 unless noted
        self.ear = 0.0          # ears perked
        self.wing = 0.0         # wings opened
        self.wide = 0.0         # eyes wide open
        self.mouth = 0.0        # mouth opened
        self.tilt = 0.0         # head tilt in degrees (-/+)
        self.look = 0.0         # eye gaze -1..1
        self.hop = 0.0          # vertical hop in canvas px (>= 0 is up)
        self.level = 0.0        # smoothed audio level driving the pose
        self.bars = [0.15] * _BELLY_BARS
        self._blink = 1.0       # 1 = open, 0 = shut
        self._blink_in = self._rng.uniform(2.0, 5.0)
        self._blink_left = 0.0
        self._dots = 0          # thought dots shown while thinking
        self.alert = False      # waiting for the wake word: ears up, eyes alert

    # ---- animation ------------------------------------------------------
    def set_status(self, status: Status) -> None:
        self.status = status

    @property
    def asleep(self) -> bool:
        return self.status == Status.LOADING

    def advance(self, dt: float, mic_level: float, out_level: float) -> None:
        self.t += dt
        s = self.status
        raw = mic_level if s == Status.LISTENING else out_level if s == Status.SPEAKING else 0.0
        rate = 22.0 if raw > self.level else 7.0          # fast attack, slow decay
        self.level = _approach(self.level, raw, rate, dt)

        ear_t, wing_t, wide_t, tilt_t, look_t, hop_t = 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
        if s == Status.LISTENING:
            ear_t, wing_t, wide_t = 1.0, 0.22 + 0.25 * self.level, 1.0
            hop_t = 2.5 * self.level
        elif s == Status.THINKING:
            ear_t, wing_t = 0.35, 0.05
            tilt_t = 7.0 * math.sin(self.t * 1.3)
            look_t = math.sin(self.t * 1.9)
        elif s == Status.SPEAKING:
            flap = 0.5 + 0.5 * math.sin(self.t * 11.0)
            ear_t = 0.45
            wing_t = 0.10 + self.level * (0.30 + 0.45 * flap)
            hop_t = 3.5 * self.level * flap
        elif self.alert and s == Status.IDLE:
            ear_t, wide_t = 0.55, 0.45
        mouth_t = min(1.0, self.level * 1.25) if s == Status.SPEAKING else 0.0

        self.ear = _approach(self.ear, ear_t, 14.0, dt)
        self.wing = _approach(self.wing, wing_t, 16.0 if s == Status.SPEAKING else 9.0, dt)
        self.wide = _approach(self.wide, wide_t, 12.0, dt)
        self.mouth = _approach(self.mouth, mouth_t, 26.0, dt)
        self.tilt = _approach(self.tilt, tilt_t, 8.0, dt)
        self.look = _approach(self.look, look_t, 10.0, dt)
        self.hop = _approach(self.hop, hop_t, 18.0, dt)
        self._advance_blink(dt)
        self._advance_bars(dt)
        self._dots = int(self.t * 2.4) % 4 if s == Status.THINKING else 0

    def _advance_blink(self, dt: float) -> None:
        if self.asleep:
            self._blink = _approach(self._blink, 0.0, 10.0, dt)
            return
        if self._blink_left > 0.0:
            self._blink_left -= dt
            self._blink = 0.05
            if self._blink_left <= 0.0:
                self._blink_in = self._rng.uniform(2.5, 6.0)
        else:
            self._blink = _approach(self._blink, 1.0, 30.0, dt)
            self._blink_in -= dt
            if self._blink_in <= 0.0:
                self._blink_left = 0.13

    def _advance_bars(self, dt: float) -> None:
        s, t = self.status, self.t
        for i in range(_BELLY_BARS):
            centre = 1.0 - abs(i - (_BELLY_BARS - 1) / 2) / _BELLY_BARS     # taller mid
            if s in (Status.LISTENING, Status.SPEAKING):
                wob = 0.55 + 0.45 * abs(math.sin(t * 9.0 + i * 1.7))
                target = 0.12 + 0.88 * self.level * centre * wob
            elif s == Status.THINKING:
                pos = (t / 1.1 % 1.0) * (_BELLY_BARS + 2) - 1
                target = 0.15 + 0.85 * max(0.0, 1.0 - abs(i - pos) / 1.4)
            else:
                target = 0.14 + 0.06 * math.sin(t * 0.9 + i * 0.5)
            rate = 18.0 if target > self.bars[i] else 8.0
            self.bars[i] = _approach(self.bars[i], target, rate, dt)

    # ---- drawing --------------------------------------------------------
    def paint(self, p: QPainter, rect: QRectF) -> None:
        """Draw into rect (square works best); keeps the 160x160 aspect."""
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        k = min(rect.width(), rect.height()) / CANVAS
        p.translate(rect.center().x() - CANVAS * k / 2, rect.center().y() - CANVAS * k / 2)
        p.scale(k, k)

        breath = math.sin(self.t * (1.1 if not self.asleep else 0.8))
        p.translate(80, 136)                       # pivot at the feet
        p.scale(1.0 + 0.012 * breath, 1.0 - 0.016 * breath)
        p.translate(-80, -136 - self.hop)
        p.translate(80, 110)                       # tilt around the neck
        p.rotate(self.tilt)
        p.translate(-80, -110)

        pen = QPen(_BLACK, _OUTLINE)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(_WHITE)

        for side in (-1, 1):
            p.drawPath(self._wing_path(side))
        for side in (-1, 1):
            p.drawPath(self._ear_path(side))
        for x in (68.0, 92.0):                      # feet
            p.drawEllipse(QPointF(x, 130), 6.0, 3.6)
        p.drawPath(self._body_path())

        self._paint_belly(p)
        self._paint_face(p)
        if self._dots:
            self._paint_thought(p)
        p.restore()

    @staticmethod
    def _x(side: int, dx: float) -> float:
        """x of a point dx pixels from the centre line, on the given side."""
        return 80.0 + side * dx

    def _body_path(self) -> QPainterPath:
        body = QPainterPath()
        body.addEllipse(QPointF(80, 100), 27, 31)
        head = QPainterPath()
        head.addEllipse(QPointF(80, 64), 26, 23)
        return body.united(head)

    def _ear_path(self, side: int) -> QPainterPath:
        lift = 9.0 * self.ear
        x = self._x
        path = QPainterPath()
        path.moveTo(x(side, 25), 62)
        path.lineTo(x(side, 31 + 3 * self.ear), 24 - lift)
        path.lineTo(x(side, 7), 45)
        path.closeSubpath()
        return path

    def _wing_path(self, side: int) -> QPainterPath:
        """Wing from the shoulder to a tip that swings out as it opens."""
        w, x = self.wing, self._x
        shoulder = QPointF(x(side, 22), 88)
        tip = QPointF(x(side, _lerp(35, 70, w)), _lerp(121, 60, w))
        base = QPointF(x(side, 20), 122)
        top_ctrl = QPointF(x(side, _lerp(40, 58, w)), _lerp(86, 50, w))
        path = QPainterPath(shoulder)
        path.quadTo(top_ctrl, tip)
        # scalloped trailing edge from the tip back to the base
        pts = [tip] + [QPointF(_lerp(tip.x(), base.x(), f), _lerp(tip.y(), base.y(), f))
                       for f in (1 / 3, 2 / 3)] + [base]
        for a, b in zip(pts, pts[1:]):
            mid = QPointF((a.x() + b.x()) / 2, (a.y() + b.y()) / 2)
            # pull each scallop toward the body so the edge looks webbed
            ctrl = QPointF(mid.x() - side * 8.0, mid.y() - 5.0 * (0.4 + w))
            path.quadTo(ctrl, b)
        path.closeSubpath()
        return path

    def _paint_belly(self, p: QPainter) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_BLACK)
        for i, h in enumerate(self.bars):
            bh = max(4.0, 24.0 * h)
            bx = 80 + (i - (_BELLY_BARS - 1) / 2) * 8.0
            p.drawRoundedRect(QRectF(bx - 2.0, 106 - bh / 2, 4.0, bh), 2.0, 2.0)

    def _paint_face(self, p: QPainter) -> None:
        eye_r = 5.6 + 1.5 * self.wide
        gaze = 2.6 * self.look
        for ex in (68.0, 92.0):
            if self.asleep or self._blink < 0.2:
                pen = QPen(_BLACK, 2.2)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawArc(QRectF(ex - 4.5, 59, 9, 7), 200 * 16, 140 * 16)  # closed eye
                continue
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_BLACK)
            ry = eye_r * (0.25 + 0.75 * self._blink)
            p.drawEllipse(QPointF(ex + gaze, 64), eye_r, ry)
            p.setBrush(_WHITE)
            p.drawEllipse(QPointF(ex + gaze + 1.8, 61.8), 1.8, 1.8)        # highlight

        mouth_y = 77.0
        if self.mouth > 0.06:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_BLACK)
            p.drawEllipse(QPointF(80, mouth_y + 1), 4.5 + 2.0 * self.mouth,
                          1.6 + 6.5 * self.mouth)
        else:
            pen = QPen(_BLACK, 2.0)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(74, mouth_y - 3, 12, 7), 200 * 16, 140 * 16)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_WHITE)
            for fx in (-2.6, 2.6):                                         # tiny fangs
                tri = QPainterPath(QPointF(80 + fx - 1.4, mouth_y + 1.6))
                tri.lineTo(80 + fx + 1.4, mouth_y + 1.6)
                tri.lineTo(80 + fx, mouth_y + 5.0)
                tri.closeSubpath()
                p.drawPath(tri)

    def _paint_thought(self, p: QPainter) -> None:
        pen = QPen(_BLACK, 1.8)
        p.setPen(pen)
        p.setBrush(_WHITE)
        for i, (x, y, r) in enumerate(((112, 40, 2.4), (120, 30, 3.2), (130, 19, 4.2))):
            if i < self._dots:
                p.drawEllipse(QPointF(x, y), r, r)
