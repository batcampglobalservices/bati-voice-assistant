from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Kind = Literal["time", "date", "weather", "web"]


@dataclass(frozen=True)
class Intent:
    kind: Kind
    query: str               # city for weather, search terms for web
    needs_network: bool
    news: bool = False       # web: use the news endpoint
    tomorrow: bool = False   # weather: tomorrow instead of now


@dataclass(frozen=True)
class LookupResult:
    """Exactly one of the two is set.

    spoken:  a finished answer built by our own code (clock, weather)
    context: UNTRUSTED web text for the LLM to summarize as data
    """
    spoken: str = ""
    context: str = ""


class LookupFailed(Exception):
    """Carries a short, speakable message."""
