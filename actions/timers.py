"""Timers and reminders kept in memory (they end when Bati quits).

TimerService is plain scheduling; make_actions() adds the voice commands.
When a timer fires, on_fire(text) is called with a sentence to announce.
"""
from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from actions.common import PREFIX, norm
from actions.numbers import DURATION_PART, parse_duration, spoken_duration
from actions.types import Action, Args, Outcome, Risk
from memory.store import clean

MAX_TIMERS = 5
MIN_SECONDS = 1
MAX_SECONDS = 24 * 3600
MAX_LABEL = 80


@dataclass
class Timer:
    seconds: int
    label: str
    due: float
    handle: threading.Timer = field(repr=False, default=None)  # type: ignore[assignment]

    @property
    def announcement(self) -> str:
        if self.label:
            return f"Reminder: {self.label}."
        spoken = spoken_duration(self.seconds)
        words = spoken.split()
        if len(words) == 2:                       # "5 minutes" -> "5 minute timer"
            return f"Your {words[0]} {words[1].rstrip('s')} timer is done."
        return f"Your timer for {spoken} is done."


class TimerService:
    def __init__(self, on_fire: Callable[[str], None] | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._on_fire = on_fire
        self._clock = clock
        self._lock = threading.Lock()
        self._timers: list[Timer] = []

    def set_callback(self, on_fire: Callable[[str], None]) -> None:
        self._on_fire = on_fire

    def add(self, seconds: int, label: str = "") -> Timer | None:
        """Start a timer; None if too many are already running."""
        with self._lock:
            if len(self._timers) >= MAX_TIMERS:
                return None
            timer = Timer(seconds, label, self._clock() + seconds)
            timer.handle = threading.Timer(seconds, self._fire, args=(timer,))
            timer.handle.daemon = True
            self._timers.append(timer)
        timer.handle.start()
        return timer

    def _fire(self, timer: Timer) -> None:
        with self._lock:
            if timer not in self._timers:
                return
            self._timers.remove(timer)
        if self._on_fire:
            self._on_fire(timer.announcement)

    def cancel_all(self) -> int:
        with self._lock:
            timers, self._timers = self._timers, []
        for t in timers:
            t.handle.cancel()
        return len(timers)

    def remaining(self) -> list[tuple[Timer, int]]:
        now = self._clock()
        with self._lock:
            return [(t, max(0, round(t.due - now))) for t in sorted(self._timers, key=lambda t: t.due)]

    def shutdown(self) -> None:
        self.cancel_all()


# ---- voice commands -----------------------------------------------------------
_SET_A = re.compile(PREFIX + r"(?:set|start|create|make)\s+(?:me\s+)?(?:a|an)\s+(?P<dur>.+?)\s+timer$")
_SET_B = re.compile(PREFIX + r"(?:set|start|create|make)\s+(?:a\s+|me\s+a\s+)?timer\s+(?:for|of)\s+(?P<dur>.+)$")
_SET_C = re.compile(PREFIX + r"timer\s+(?:for\s+)?(?P<dur>.+)$")
_REMIND_A = re.compile(PREFIX + r"remind me\s+(?:in|after)\s+(?P<dur>.+?)\s+(?:to|that)\s+(?P<label>.+)$")
_REMIND_B = re.compile(PREFIX + r"remind me\s+to\s+(?P<label>.+?)\s+(?:in|after)\s+(?P<dur>.+)$")
_CANCEL = re.compile(PREFIX + r"(?:cancel|stop|clear|delete|remove)\s+(?:the\s+|all\s+|my\s+|all my\s+|all the\s+)?"
                     r"(?:timers?|reminders?|alarms?)$")
_LEFT = re.compile(PREFIX + r"(?:how (?:much time|long)(?: is)? (?:left|remaining)(?: on (?:the|my) (?:timer|reminder))?"
                   r"|how long (?:until|till) (?:the|my) (?:timer|reminder)(?: goes off| is done| rings)?"
                   r"|when does (?:the|my) timer (?:go off|ring|end)|(?:check|show) (?:the|my) timers?)$")
_ONLY_DURATION = re.compile(rf"^(?:(?:{DURATION_PART.pattern})(?:\s*(?:and|,)?\s*)?)+$", re.IGNORECASE)


def _valid_duration(text: str) -> int | None:
    """Seconds from a phrase that is *only* a duration ('5 minutes'); else None."""
    t = norm(text)
    if t not in ("half an hour", "half a hour") and not _ONLY_DURATION.match(t):
        return None
    secs = parse_duration(t)
    return secs if secs is not None else None


def make_actions(service: TimerService) -> list[Action]:
    def parse_set(text: str) -> Args | None:
        t = norm(text)
        for pattern in (_SET_A, _SET_B, _SET_C):
            if m := pattern.match(t):
                secs = _valid_duration(m.group("dur"))
                if secs is not None:
                    return {"seconds": secs, "label": ""}
        for pattern in (_REMIND_A, _REMIND_B):
            if m := pattern.match(t):
                secs = _valid_duration(m.group("dur"))
                label = clean(m.group("label"))[:MAX_LABEL]
                if secs is not None and label:
                    return {"seconds": secs, "label": label}
        return None

    def run_set(args: Args) -> Outcome:
        secs, label = int(args["seconds"]), str(args["label"])
        if not MIN_SECONDS <= secs <= MAX_SECONDS:
            return Outcome("I can set timers from one second up to 24 hours.")
        if service.add(secs, label) is None:
            return Outcome(f"I already have {MAX_TIMERS} timers running. Cancel one first.")
        what = "a reminder" if label else "a timer"
        return Outcome(f"Okay, {what} for {spoken_duration(secs)}.", f"{what} {spoken_duration(secs)}")

    def parse_cancel(text: str) -> Args | None:
        return {} if _CANCEL.match(norm(text)) else None

    def run_cancel(_a: Args) -> Outcome:
        n = service.cancel_all()
        return Outcome("Cancelled." if n else "There are no timers running.", "timers cancelled" if n else "")

    def parse_left(text: str) -> Args | None:
        return {} if _LEFT.match(norm(text)) else None

    def run_left(_a: Args) -> Outcome:
        items = service.remaining()
        if not items:
            return Outcome("There are no timers running.")
        timer, left = items[0]
        extra = f" You have {len(items)} running." if len(items) > 1 else ""
        what = "reminder" if timer.label else "timer"
        return Outcome(f"{spoken_duration(left) if left else 'Less than a second'} left on the {what}.{extra}")

    return [Action("timer.set", Risk.SAFE, parse_set, run_set),
            Action("timer.cancel", Risk.SAFE, parse_cancel, run_cancel),
            Action("timer.left", Risk.SAFE, parse_left, run_left)]
