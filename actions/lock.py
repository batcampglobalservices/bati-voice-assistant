"""Lock the screen. Reversible, but annoying if misheard, so it asks first."""
from __future__ import annotations

import re

from actions import runner
from actions.common import PREFIX, norm
from actions.types import Action, Args, Outcome, Risk

_LOCK = re.compile(PREFIX + r"lock\s+(?:the\s+|my\s+)?(?:screen|computer|laptop|pc|session)$")


def parse(text: str) -> Args | None:
    return {} if _LOCK.match(norm(text)) else None


def run(_args: Args) -> Outcome:
    ok = runner.run(["loginctl", "lock-session"]).ok
    return Outcome("Locking the screen." if ok else "I couldn't lock the screen.",
                   "lock screen" if ok else "")


ACTION = Action("lock", Risk.CONFIRM, parse, run,
                confirm_prompt=lambda _a: "Lock the screen? Say yes to confirm.")
