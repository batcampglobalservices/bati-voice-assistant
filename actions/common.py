"""Shared parsing helpers for actions."""
from __future__ import annotations

import re

PREFIX = (r"^(?:(?:hey |ok |okay )?bati[, ]+)?"
          r"(?:(?:please|can you|could you|would you|will you)[, ]+)*(?:please )?")


def norm(text: str) -> str:
    """Lowercase, one line, no trailing punctuation."""
    return re.sub(r"\s+", " ", text.lower().replace("’", "'")).strip(" .!?,")
