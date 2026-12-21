"""Events the assistant emits. Any front-end (GUI, CLI, tests) can listen."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable, Literal


class Status(str, Enum):
    LOADING = "loading"
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"


Role = Literal["user", "bati", "system"]


@dataclass(frozen=True)
class StatusChanged:
    status: Status


@dataclass(frozen=True)
class SessionChanged:
    """A conversation started (active=True) or ended (active=False)."""
    active: bool


@dataclass(frozen=True)
class WakeChanged:
    """Wake word listening turned on/off. phrase is what to say ('' = not known yet)."""
    enabled: bool
    phrase: str = ""


@dataclass(frozen=True)
class WakeHeard:
    """The wake word was heard; a conversation is about to start."""


@dataclass(frozen=True)
class ScreenChanged:
    """Screen reading turned on/off."""
    enabled: bool


@dataclass(frozen=True)
class ActionsChanged:
    """Voice actions turned on/off."""
    enabled: bool


@dataclass(frozen=True)
class MemoryChanged:
    """The set of remembered facts changed; count is how many there are now."""
    count: int


@dataclass(frozen=True)
class Message:
    """A transcript line. append=True extends the previous message;
    replace=True rewrites it (used to cut a reply down to what was heard)."""
    role: Role
    text: str
    append: bool = False
    replace: bool = False
    seconds: float = 0.0   # how long this text takes to say (0 = unknown)


@dataclass(frozen=True)
class Failure:
    message: str


Event = StatusChanged | SessionChanged | WakeChanged | WakeHeard | MemoryChanged | ActionsChanged | ScreenChanged | Message | Failure
Listener = Callable[[Event], None]
