"""Speaker volume through PipeWire (wpctl). Clamped to 0-100%, never above."""
from __future__ import annotations

import re

from actions import runner
from actions.common import PREFIX, norm
from actions.numbers import NUMBER, to_number
from actions.types import Action, Args, Outcome, Risk

SINK = "@DEFAULT_AUDIO_SINK@"
STEP = 10

_SET = re.compile(PREFIX + rf"(?:set|change|turn|put|make)?\s*(?:the |your )?(?:volume|sound)\s*"
                  rf"(?:to|at)?\s*(?P<n>{NUMBER})\s*(?:%|percent)?$")
_MUTE = re.compile(PREFIX + r"mute(?: the)?(?: sound| volume| audio)?$")
_UNMUTE = re.compile(PREFIX + r"un-?mute(?: the)?(?: sound| volume| audio)?$")
_GET = re.compile(PREFIX + r"(?:what(?:'s| is) )?(?:the )?(?:current )?volume(?: level)?(?: now)?$"
                  r"|" + PREFIX + r"how loud is it$")
_UP = re.compile(PREFIX + r"(?:(?:turn|make|put|bring) (?:it|the volume|the sound) (?:up|louder|higher)"
                 r"|(?:turn|volume) up(?: the volume)?|louder|(?:raise|increase|turn up) the volume"
                 r"|volume (?:higher|louder))$")
_DOWN = re.compile(PREFIX + r"(?:(?:turn|make|put|bring) (?:it|the volume|the sound) (?:down|quieter|lower|softer)"
                   r"|(?:turn|volume) down(?: the volume)?|quieter|softer|(?:lower|decrease|turn down|reduce) the volume"
                   r"|volume (?:lower|quieter))$")


def parse(text: str) -> Args | None:
    t = norm(text)
    if m := _SET.match(t):
        n = to_number(m.group("n"))
        if n is None or n != int(n):
            return None
        return {"op": "set", "percent": max(0, min(100, int(n)))}
    if _UNMUTE.match(t):
        return {"op": "unmute"}
    if _MUTE.match(t):
        return {"op": "mute"}
    if _GET.match(t):
        return {"op": "get"}
    if _UP.match(t):
        return {"op": "step", "delta": STEP}
    if _DOWN.match(t):
        return {"op": "step", "delta": -STEP}
    return None


def current_percent() -> int | None:
    result = runner.run(["wpctl", "get-volume", SINK])
    m = re.search(r"Volume:\s*([0-9.]+)", result.stdout)
    return round(float(m.group(1)) * 100) if result.ok and m else None


def is_muted() -> bool | None:
    result = runner.run(["wpctl", "get-volume", SINK])
    return ("[MUTED]" in result.stdout) if result.ok else None


def _set_percent(percent: int) -> bool:
    percent = max(0, min(100, int(percent)))                      # validated: only a clamped int is used
    return runner.run(["wpctl", "set-volume", "-l", "1.0", SINK, f"{percent}%"]).ok


def run(args: Args) -> Outcome:
    op = args["op"]
    if op == "mute" or op == "unmute":
        ok = runner.run(["wpctl", "set-mute", SINK, "1" if op == "mute" else "0"]).ok
        word = "muted" if op == "mute" else "unmuted"
        if not ok:
            return Outcome("I couldn't change the sound.", ok=False, cause="the sound system rejected the command")
        if is_muted() is not (op == "mute"):                          # read it back
            return Outcome(f"I tried, but the sound isn't {word}.", ok=False,
                           cause="the sound system didn't change after the command")
        return Outcome(f"Okay, {word}.", word)
    now = current_percent()
    if op == "get":
        return Outcome(f"The volume is at {now} percent." if now is not None
                       else "I couldn't read the volume.")
    target = int(args["percent"]) if op == "set" else None
    if op == "step":
        if now is None:
            return Outcome("I couldn't read the volume.")
        target = max(0, min(100, now + int(args["delta"])))
    assert target is not None
    if not _set_percent(target):
        return Outcome("I couldn't change the volume.", ok=False, cause="the sound system rejected the command")
    after = current_percent()                                         # read it back
    if after is None or abs(after - target) > 2:
        return Outcome("I tried, but the volume didn't change.", ok=False,
                       cause=f"I asked for {target} percent but it reads {after} percent")
    return Outcome(f"Volume {'set to' if op == 'set' else 'now at'} {target} percent.",
                   f"volume {target}%")


ACTION = Action("volume", Risk.SAFE, parse, run)
