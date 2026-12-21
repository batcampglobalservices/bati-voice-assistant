"""Time and date straight from the system clock. Never uses the network."""
from __future__ import annotations

from datetime import datetime

from lookup.types import Intent


def answer(intent: Intent, now: datetime | None = None) -> str:
    now = now or datetime.now().astimezone()
    if intent.kind == "time":
        return f"It's {now.strftime('%-I:%M %p')}."
    return f"Today is {now.strftime('%A, %B %-d')}."
