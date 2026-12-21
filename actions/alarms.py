"""Alarms and clock-time reminders that survive Bati being closed.

"set an alarm for 7 am", "wake me up at 6:30", "remind me at 3 pm to call Sam".
Each one becomes a transient systemd *user* timer that shows a desktop
notification (with the alarm sound) at the chosen time, whether or not Bati is
running. They last until the next reboot or log-out. Short "in 10 minutes" timers
stay in timers.py, which can speak out loud while Bati is open.

Only fixed argv templates are used; the reminder text is passed as one argument
after `--`, never to a shell.
"""
from __future__ import annotations

import re
import secrets
from collections.abc import Callable
from datetime import datetime, timedelta

from actions import runner
from actions.common import PREFIX, norm
from actions.types import Action, Args, Outcome, Risk
from memory.store import clean

MAX_ALARMS = 10
MAX_LABEL = 80
PREFIX_UNIT = "bati-alarm-"
_UNIT = re.compile(r"^bati-alarm-[0-9a-f]{8}\.timer$")

_T = (r"(?P<h>\d{1,2})(?:[: ](?P<m>[0-5]\d))?\s*(?P<ap>[ap]\.?\s?m\b\.?)?")
_AT = rf"(?:at|for|by)\s+{_T}"
_TOM = r"(?P<tom>\s+tomorrow)?"

_ALARM = re.compile(PREFIX + r"(?:set|make|create|add)\s+(?:me\s+)?(?:an?\s+)?(?:alarm|wake[- ]up call)\s*"
                    rf"(?:for\s+)?(?:(?P<tom0>tomorrow)\s+)?{_AT.replace('(?:at|for|by)', '(?:at|for)?', 1)}{_TOM}$")
_WAKE = re.compile(PREFIX + rf"wake me(?: up)?\s+(?:(?P<tom0>tomorrow)\s+)?{_AT}{_TOM}$")
_REMIND_A = re.compile(PREFIX + rf"(?:remind me|set a reminder)\s+(?:(?P<tom0>tomorrow)\s+)?{_AT}{_TOM}"
                       r"\s+(?:to|that)\s+(?P<label>.+)$")
_REMIND_B = re.compile(PREFIX + r"remind me\s+to\s+(?P<label>.+?)\s+"
                       rf"(?:(?P<tom0>tomorrow)\s+)?{_AT}{_TOM}$")
_LIST = re.compile(PREFIX + r"(?:what|which|list|show|read)(?: are| is)?(?: me)?(?: my| the)? (?:alarms?|reminders?)"
                   r"(?: do i have| i have| are set| i set| are there)?$|"
                   + PREFIX + r"(?:do i have|have i got) any (?:alarms?|reminders?)(?: set)?$")
_CANCEL = re.compile(PREFIX + r"(?:cancel|clear|delete|remove|stop)\s+(?:the\s+|all\s+|my\s+|all my\s+|all the\s+)?alarms?$")

Runner = Callable[..., runner.Result]


def _time_args(m: re.Match[str], label: str = "") -> Args | None:
    h = int(m.group("h"))
    minute = int(m.group("m") or 0)
    ap = (m.group("ap") or "").replace(".", "").replace(" ", "")[:1]      # "a", "p" or ""
    if ap and not 1 <= h <= 12:
        return None
    if not ap and h > 23:
        return None
    tom = bool(m.groupdict().get("tom0") or m.groupdict().get("tom"))
    return {"h": h, "m": minute, "ap": ap, "tomorrow": tom, "label": label}


def parse(text: str) -> Args | None:
    t = norm(text)
    for pattern in (_ALARM, _WAKE):
        if m := pattern.match(t):
            return _time_args(m)
    for pattern in (_REMIND_A, _REMIND_B):
        if m := pattern.match(t):
            label = clean(m.group("label"))[:MAX_LABEL]
            return _time_args(m, label) if label else None
    return None


def resolve(args: Args, now: datetime) -> datetime:
    """The next moment that matches the spoken time (a bare '3' means the soonest 3 am/pm)."""
    h, minute, ap = int(args["h"]), int(args["m"]), str(args["ap"])
    if ap:
        hours = [h % 12 + (12 if ap == "p" else 0)]
    elif h == 0 or h > 12:
        hours = [h]
    elif not args["label"]:                      # a bare "wake me at 6" means the morning
        hours = [12 if h == 12 else h]
    else:
        hours = [h % 12, h % 12 + 12]
    base = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if args["tomorrow"]:
        base += timedelta(days=1)
        return min(base.replace(hour=x, minute=minute) for x in hours)
    options = [base.replace(hour=x, minute=minute) for x in hours]
    options += [o + timedelta(days=1) for o in options]
    return min(o for o in options if o > now)


def spoken_time(when: datetime, now: datetime) -> str:
    h12 = when.hour % 12 or 12
    clock = f"{h12}" + (f":{when.minute:02d}" if when.minute else "") + (" AM" if when.hour < 12 else " PM")
    day = ("" if when.date() == now.date()
           else " tomorrow" if when.date() == (now + timedelta(days=1)).date()
           else f" on {when:%A}")
    return clock + day


def _systemctl(args: list[str], run: Runner) -> runner.Result:
    return run(["systemctl", "--user", *args])


def list_alarms(run: Runner = runner.run) -> list[tuple[str, str]]:
    """[(timer unit, description)] for alarms that are still waiting."""
    r = _systemctl(["list-units", "--type=timer", "--no-legend", "--plain", "--no-pager",
                    f"{PREFIX_UNIT}*.timer"], run)
    items = []
    for line in r.stdout.splitlines() if r.ok else []:
        parts = line.split(None, 4)
        if len(parts) >= 4 and _UNIT.match(parts[0]) and parts[2] == "active":
            items.append((parts[0], parts[4] if len(parts) > 4 else ""))
    return items


def make_actions(run: Runner = runner.run,
                 now: Callable[[], datetime] = datetime.now) -> list[Action]:
    def run_set(args: Args) -> Outcome:
        if len(list_alarms(run)) >= MAX_ALARMS:
            return Outcome(f"I already have {MAX_ALARMS} alarms set. Cancel some first.")
        current = now()
        when = resolve(args, current)
        label = str(args["label"])
        unit = PREFIX_UNIT + secrets.token_hex(4)
        body = label or "Alarm"
        argv = ["systemd-run", "--user", "--collect", f"--unit={unit}",
                f"--description=Bati: {when:%a %H:%M} {body}",
                f"--on-calendar={when:%Y-%m-%d %H:%M:%S}",
                "--timer-property=AccuracySec=1s", "--timer-property=RemainAfterElapse=no",
                "--", "notify-send", "--urgency=critical", "--app-name=Bati", "--expire-time=0",
                "--hint=string:sound-name:alarm-clock-elapsed", "--",
                "Bati", body.replace("&", "and")]
        if not run(argv, timeout=10.0).ok:
            return Outcome("I couldn't set that alarm.", ok=False, cause="the system timer service refused it")
        if f"{unit}.timer" not in [u for u, _ in list_alarms(run)]:       # read it back
            return Outcome("I tried, but the alarm didn't register.", ok=False,
                           cause="the timer was created but isn't waiting")
        what = "reminder" if label else "alarm"
        return Outcome(f"Okay, {what} for {spoken_time(when, current)}.",
                       f"{what} {when:%H:%M}")

    def parse_list(text: str) -> Args | None:
        return {} if _LIST.match(norm(text)) else None

    def run_list(_a: Args) -> Outcome:
        items = list_alarms(run)
        if not items:
            return Outcome("You have no alarms set.")
        return Outcome(f"You have {len(items)} alarm{'s' if len(items) != 1 else ''} set.",
                       f"{len(items)} alarms")

    def parse_cancel(text: str) -> Args | None:
        return {} if _CANCEL.match(norm(text)) else None

    def run_cancel(_a: Args) -> Outcome:
        units = [u for u, _ in list_alarms(run)]
        for u in units:                                  # names were validated by list_alarms
            _systemctl(["stop", u], run)
        return Outcome("Alarms cancelled." if units else "You have no alarms set.",
                       "alarms cancelled" if units else "")

    return [Action("alarm.set", Risk.SAFE, parse, run_set),
            Action("alarm.list", Risk.SAFE, parse_list, run_list),
            Action("alarm.cancel", Risk.SAFE, parse_cancel, run_cancel)]
