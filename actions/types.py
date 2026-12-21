"""Shared types for voice actions."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import Enum

Args = Mapping[str, object]


class Risk(str, Enum):
    SAFE = "safe"           # reversible, harmless: runs immediately
    CONFIRM = "confirm"     # asks "say yes to confirm" first


@dataclass(frozen=True)
class Outcome:
    spoken: str             # what Bati says
    detail: str = ""        # short note for the transcript ("volume 40%")
    ok: bool = True         # did it really happen? (checked, not assumed)
    cause: str = ""         # when not ok: a short speakable reason, for "why did that fail?"


@dataclass(frozen=True)
class Action:
    name: str                                   # e.g. "volume.set"
    risk: Risk
    parse: Callable[[str], Args | None]         # user text -> validated args, or None
    run: Callable[[Args], Outcome]
    confirm_prompt: Callable[[Args], str] | None = None   # required for Risk.CONFIRM
    # "is what this action talks to up yet?" Lets "open Spotify and play music" wait for
    # Spotify to start before the second step runs.
    ready: Callable[[], bool] | None = None

    def __post_init__(self) -> None:
        if self.risk is Risk.CONFIRM and self.confirm_prompt is None:
            raise ValueError(f"{self.name}: a CONFIRM action needs a confirm_prompt")
