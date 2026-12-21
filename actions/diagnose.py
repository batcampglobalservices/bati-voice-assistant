"""Ask Bati what happened: "why did that fail?", "did that work?", "what went wrong?".

Answers come from the record of what Bati actually did and checked, never from the
language model, so they cannot be made up.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Sequence

from actions.common import PREFIX, norm
from actions.types import Action, Args, Outcome, Risk

_WHY = re.compile(PREFIX + r"(?:why (?:did|didn't|did not|does|doesn't|is) (?:that|it|this)(?: not)? (?:fail|work|open|happen|go wrong|run)"
                  r"|what (?:went wrong|was the (?:problem|error|issue)|happened|is the (?:problem|issue)|'s wrong)"
                  r"|what(?:'s| is) wrong with (?:that|it)|why (?:not|didn't that work))$")
_DID = re.compile(PREFIX + r"(?:did (?:that|it|you do it|that happen)(?: really)?(?: work| happen| go through)?"
                  r"|was (?:that|it) (?:successful|a success|done)|is it done|did it go through)$")

_WHAT = {"apps.open": "Opening the app", "spotify": "That Spotify command", "spotify.search": "Playing that song",
         "alarm.set": "Setting the alarm", "volume": "Changing the volume", "timer.set": "Setting the timer",
         "lock": "Locking the screen"}


def make_action(history: Callable[[], Sequence]) -> Action:
    def parse(text: str) -> Args | None:
        t = norm(text)
        if _WHY.match(t):
            return {"ask": "why"}
        if _DID.match(t):
            return {"ask": "did"}
        return None

    def run(args: Args) -> Outcome:
        records = list(history())
        if not records:
            return Outcome("I haven't done anything yet.")
        last = records[-1]
        what = _WHAT.get(last.name, "That")
        if last.ok:
            if args["ask"] == "why":
                return Outcome(f"It didn't fail. {last.spoken}")
            return Outcome(f"Yes. {last.spoken}")
        cause = last.cause or "I don't know why"
        if args["ask"] == "did":
            return Outcome(f"No. {what} didn't work, because {cause}.")
        return Outcome(f"{what} failed because {cause}.")

    return Action("diagnose", Risk.SAFE, parse, run)
