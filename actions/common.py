"""Shared parsing helpers for actions."""
from __future__ import annotations

import re

PREFIX = (r"^(?:(?:hey |ok |okay )?bati[, ]+)?"
          r"(?:(?:please|can you|could you|would you|will you|i want you to|i need you to"
          r"|i'd like you to|i would like you to|i want to|i'd like to|i would like to|i need to"
          r"|let's|lets|go ahead and|just)[, ]+)*(?:please )?")

_FILLER = re.compile(r"[\s,]+(?:please|thanks|thank you|for me|now|right now|real quick|quickly"
                     r"|on my (?:computer|pc|laptop|desktop|machine)|on the computer)[\s.!?]*$", re.I)


def strip_filler(text: str) -> str:
    """'Open Spotify for me, please.' -> 'Open Spotify'. Politeness is not part of the command."""
    prev = None
    while prev != text:
        prev, text = text, _FILLER.sub("", text).strip()
    return text


def norm(text: str) -> str:
    """Lowercase, one line, no trailing punctuation."""
    return re.sub(r"\s+", " ", text.lower().replace("’", "'")).strip(" .!?,")
