"""Turns the user's words into at most one allowlisted action.

handle(text) is the single entry point and the only thing the assistant calls.
It is given the user's own transcript and nothing else.
"""
from __future__ import annotations

import logging
import re
import time
from collections import deque
from collections.abc import Callable, Sequence

from actions.common import strip_filler
from actions.types import Action, Args, Risk

log = logging.getLogger("bati.actions")

_YES = re.compile(r"^(?:yes|yeah|yep|yup|sure|confirm|do it|go ahead|please do|yes please)\b", re.I)
_NO = re.compile(r"^(?:no|nope|nah|cancel|don'?t|never ?mind|stop)\b", re.I)

CONFIRM_SECONDS = 20.0      # a "say yes" prompt expires after this long
MAX_PER_MINUTE = 8


def _loggable(args: Args) -> dict[str, object]:
    """Audit-safe view of the arguments: numbers and short enums, never free text."""
    return {k: (v if isinstance(v, (int, float, bool)) or (isinstance(v, str) and len(v) <= 20
                                                           and k != "label") else "<text>")
            for k, v in args.items()}


class ActionRouter:
    def __init__(self, actions: Sequence[Action],
                 on_action: Callable[[str], None] | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 max_per_minute: int = MAX_PER_MINUTE) -> None:
        self._actions = list(actions)
        self._on_action = on_action or (lambda detail: None)
        self._clock = clock
        self._max = max_per_minute
        self._recent: deque[float] = deque()
        self._pending: tuple[Action, Args, float] | None = None

    def set_on_action(self, callback: Callable[[str], None]) -> None:
        self._on_action = callback

    @property
    def names(self) -> list[str]:
        return [a.name for a in self._actions]

    def reset(self) -> None:
        """Forget any half-finished confirmation (a session began or ended)."""
        self._pending = None

    def handle(self, text: str) -> str | None:
        """Spoken reply if `text` was an action request (or a confirmation), else None."""
        pending, self._pending = self._pending, None
        if pending is not None:
            action, args, asked = pending
            answer = text.strip().rstrip(".!? ")
            if self._clock() - asked > CONFIRM_SECONDS:
                pass                                          # too late: treat as a new request
            elif _YES.match(answer):
                return self._execute(action, args)
            elif _NO.match(answer):
                log.info("ACTION %s cancelled by user", action.name)
                return "Okay, cancelled."
            # anything else is simply a new request
        text = strip_filler(text)
        for action in self._actions:
            args = action.parse(text)
            if args is None:
                continue
            if self._rate_limited():
                log.warning("ACTION %s refused: rate limit", action.name)
                return "I'm doing that too often. Give me a moment."
            if action.risk is Risk.CONFIRM:
                self._pending = (action, args, self._clock())
                assert action.confirm_prompt is not None
                return action.confirm_prompt(args)
            return self._execute(action, args)
        return None

    def _rate_limited(self) -> bool:
        now = self._clock()
        while self._recent and now - self._recent[0] > 60:
            self._recent.popleft()
        return len(self._recent) >= self._max

    def _execute(self, action: Action, args: Args) -> str:
        self._recent.append(self._clock())
        try:
            outcome = action.run(args)
        except Exception:  # noqa: BLE001 - never let an action take the session down
            log.exception("ACTION %s failed args=%s", action.name, _loggable(args))
            return "Sorry, I couldn't do that."
        log.info("ACTION %s args=%s ok", action.name, _loggable(args))
        if outcome.detail:
            self._on_action(outcome.detail)
        return outcome.spoken
