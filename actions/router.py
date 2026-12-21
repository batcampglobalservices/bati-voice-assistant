"""Turns the user's words into at most one allowlisted action.

handle(text) is the single entry point and the only thing the assistant calls.
It is given the user's own transcript and nothing else.
"""
from __future__ import annotations

import logging
import re
import time
from collections import deque
from dataclasses import dataclass
from itertools import combinations
from collections.abc import Callable, Sequence

from actions.common import strip_filler
from actions.types import Action, Args, Risk

log = logging.getLogger("bati.actions")

_YES = re.compile(r"^(?:yes|yeah|yep|yup|sure|confirm|do it|go ahead|please do|yes please)\b", re.I)
_NO = re.compile(r"^(?:no|nope|nah|cancel|don'?t|never ?mind|stop)\b", re.I)

CONFIRM_SECONDS = 20.0      # a "say yes" prompt expires after this long
MAX_PER_MINUTE = 8
MAX_CHAIN = 3               # "do this and that and the other"
READY_SECONDS = 25.0        # how long a chained step waits for an app it just opened
_JOIN = re.compile(r"\s*(?:,\s*)?\b(?:and then|and also|and|then|after that)\b\s*", re.I)
_LEAD = re.compile(r"^(?:and|then|also|after that)\s+", re.I)


def _loggable(args: Args) -> dict[str, object]:
    """Audit-safe view of the arguments: numbers and short enums, never free text."""
    return {k: (v if isinstance(v, (int, float, bool)) or (isinstance(v, str) and len(v) <= 20
                                                           and k != "label") else "<text>")
            for k, v in args.items()}


@dataclass(frozen=True)
class Record:
    """What happened to one action: kept so Bati can answer "why did that fail?"."""
    name: str
    ok: bool
    spoken: str
    cause: str = ""


class ActionRouter:
    def __init__(self, actions: Sequence[Action],
                 on_action: Callable[[str], None] | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 max_per_minute: int = MAX_PER_MINUTE,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self._sleep = sleep
        self.history: deque[Record] = deque(maxlen=20)
        self._say: Callable[[str], None] | None = None
        self._actions = list(actions)
        self._on_action = on_action or (lambda detail: None)
        self._clock = clock
        self._max = max_per_minute
        self._recent: deque[float] = deque()
        self._pending: tuple[Action, Args, float] | None = None

    def register(self, action: Action) -> None:
        self._actions.append(action)

    def set_say(self, say: Callable[[str], None] | None) -> None:
        """Lets a chained command speak a step now instead of waiting for the whole chain."""
        self._say = say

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
        return self._chain(text)

    # -- "open spotify and play music" ----------------------------------------------------
    def _match(self, text: str) -> tuple[Action, Args] | None:
        text = _LEAD.sub("", strip_filler(text.strip()))
        for action in self._actions:
            args = action.parse(text)
            if args is not None:
                return action, args
        return None

    def _split(self, text: str) -> list[tuple[Action, Args]] | None:
        """Cut at "and"/"then" so that EVERY piece is a complete command by itself.

        "play Simon and Garfunkel" or "remind me to buy milk and eggs" never split: the
        whole sentence is tried first, and a piece that isn't a command rejects the cut.
        """
        cuts = [m.span() for m in _JOIN.finditer(text)]
        for pieces in range(2, MAX_CHAIN + 1):
            for chosen in combinations(cuts, pieces - 1):
                bounds = [0, *[x for span in chosen for x in span], len(text)]
                parts = [text[bounds[i]:bounds[i + 1]] for i in range(0, len(bounds), 2)]
                matched = [self._match(p) for p in parts]
                if all(matched):
                    return matched  # type: ignore[return-value]
        return None

    def _chain(self, text: str) -> str | None:
        steps = self._split(text)
        if steps is None:
            return None
        if any(a.risk is Risk.CONFIRM for a, _ in steps):
            return "I'll do one thing at a time. Tell me that one on its own."
        if self._rate_limited():
            log.warning("ACTION chain refused: rate limit")
            return "I'm doing that too often. Give me a moment."
        log.info("ACTION chain %s", " + ".join(a.name for a, _ in steps))
        said: list[str] = []
        for i, (action, args) in enumerate(steps):
            if i and steps[i - 1][0].name == "apps.open" and action.ready is not None:
                if self._say and said:                      # don't sit silent while it starts
                    self._say(" ".join(said))
                    said = []
                self._wait_ready(action)
            spoken, ok = self._run(action, args)
            said.append(spoken)
            if not ok:
                break                                       # a step failed: the rest would not make sense
        return " ".join(said)

    def _wait_ready(self, action: Action) -> None:
        assert action.ready is not None
        start = self._clock()
        while self._clock() - start < READY_SECONDS:
            try:
                if action.ready():
                    return
            except Exception:  # noqa: BLE001
                log.exception("ACTION %s readiness check failed", action.name)
                return
            self._sleep(1.0)
        log.warning("ACTION %s: app not ready after %.0fs", action.name, READY_SECONDS)

    def _rate_limited(self) -> bool:
        now = self._clock()
        while self._recent and now - self._recent[0] > 60:
            self._recent.popleft()
        return len(self._recent) >= self._max

    def _run(self, action: Action, args: Args) -> tuple[str, bool]:
        """Run one action; returns (what to say, whether it really worked)."""
        self._recent.append(self._clock())
        try:
            outcome = action.run(args)
        except Exception as exc:  # noqa: BLE001 - never let an action take the session down
            log.exception("ACTION %s failed args=%s", action.name, _loggable(args))
            spoken = "Sorry, I couldn't do that."
            self.history.append(Record(action.name, False, spoken,
                                       f"something unexpected went wrong ({type(exc).__name__})"))
            return spoken, False
        if outcome.ok:
            log.info("ACTION %s args=%s ok", action.name, _loggable(args))
        else:
            log.warning("ACTION %s args=%s FAILED cause=%s", action.name, _loggable(args),
                        outcome.cause or "unknown")
        if action.name != "diagnose":                       # asking what happened must not rewrite it
            self.history.append(Record(action.name, outcome.ok, outcome.spoken, outcome.cause))
        if outcome.detail and outcome.ok:
            self._on_action(outcome.detail)
        return outcome.spoken, outcome.ok

    def _execute(self, action: Action, args: Args) -> str:
        return self._run(action, args)[0]
