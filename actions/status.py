"""Read-only system status: battery, CPU, memory, disk. No commands run."""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

from actions.common import PREFIX, norm
from actions.types import Action, Args, Outcome, Risk

_ASK = PREFIX + r"(?:what(?:'s| is| are)|how(?: much| busy| full)?|check|tell me|is|are|show me)\b"
_PATTERNS = {
    "battery": re.compile(_ASK + r".*\b(?:battery|charging|plugged in)\b"),
    "cpu": re.compile(_ASK + r".*\b(?:cpu|processor)\b"),
    "memory": re.compile(_ASK + r".*\b(?:ram|memory)\b.*\b(?:free|used|left|usage|available|is there|do i have)\b"
                         r"|" + _ASK + r".*\b(?:free|used|left|available) (?:ram|memory)\b"
                         r"|" + _ASK + r".*\b(?:ram)\b"),
    "disk": re.compile(_ASK + r".*\b(?:disk|storage|drive)\b.*\b(?:space|free|left|usage|full)\b"
                       r"|" + _ASK + r".*\b(?:free|left|available) (?:disk|storage|space)\b"
                       r"|" + _ASK + r".*\b(?:disk|storage) space\b"),
}


def parse(text: str) -> Args | None:
    t = norm(text)
    if "remember" in t:                 # "what do you remember" is the memory feature
        return None
    for kind, pattern in _PATTERNS.items():
        if pattern.match(t):
            return {"kind": kind}
    return None


# ---- readers (paths injectable for tests) ------------------------------------
def read_battery(base: Path = Path("/sys/class/power_supply")) -> tuple[int, str] | None:
    for bat in sorted(base.glob("BAT*")):
        try:
            return (int((bat / "capacity").read_text()),
                    (bat / "status").read_text().strip().lower())
        except (OSError, ValueError):
            continue
    return None


def read_cpu_percent(stat: Path = Path("/proc/stat"), sample: float = 0.3) -> float | None:
    def snap() -> tuple[int, int] | None:
        try:
            fields = [int(x) for x in stat.read_text().splitlines()[0].split()[1:]]
        except (OSError, ValueError, IndexError):
            return None
        return sum(fields) - fields[3] - (fields[4] if len(fields) > 4 else 0), sum(fields)
    a = snap()
    time.sleep(sample)
    b = snap()
    if not a or not b or b[1] == a[1]:
        return None
    return 100.0 * (b[0] - a[0]) / (b[1] - a[1])


def read_memory(meminfo: Path = Path("/proc/meminfo")) -> tuple[float, float] | None:
    try:
        values = {k: int(v.split()[0]) for k, v in
                  (line.split(":", 1) for line in meminfo.read_text().splitlines() if ":" in line)}
        return values["MemAvailable"] / 1048576, values["MemTotal"] / 1048576
    except (OSError, KeyError, ValueError):
        return None


def read_disk(path: str = "/") -> tuple[float, float] | None:
    try:
        st = os.statvfs(path)
    except OSError:
        return None
    return st.f_bavail * st.f_frsize / 1e9, st.f_blocks * st.f_frsize / 1e9


def run(args: Args) -> Outcome:
    kind = args["kind"]
    if kind == "battery":
        bat = read_battery()
        if bat is None:
            return Outcome("I can't find a battery on this machine.")
        pct, state = bat
        suffix = {"charging": " and charging", "discharging": " and not charging",
                  "full": " and fully charged"}.get(state, "")
        return Outcome(f"The battery is at {pct} percent{suffix}.")
    if kind == "cpu":
        cpu = read_cpu_percent()
        return Outcome("I couldn't read the CPU." if cpu is None
                       else f"The CPU is about {round(cpu)} percent busy.")
    if kind == "memory":
        mem = read_memory()
        return Outcome("I couldn't read the memory." if mem is None
                       else f"{mem[0]:.1f} gigabytes of {mem[1]:.1f} are free.")
    disk = read_disk()
    return Outcome("I couldn't read the disk." if disk is None
                   else f"{disk[0]:.0f} gigabytes free of {disk[1]:.0f} on the main disk.")


ACTION = Action("status", Risk.SAFE, parse, run)
