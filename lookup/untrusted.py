"""Everything that comes from the web is untrusted text. This module turns it
into inert, size-limited plain text before the LLM ever sees it.

It removes what could be used to break out of our prompt structure (angle
brackets, newlines, control and zero-width characters). Even so, nothing the
LLM says in a search turn is ever executed: its output only goes to speech.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import urlparse

import config

MAX_TOKENS = config.SEARCH_TOKENS   # default 800
CHARS_PER_TOKEN = 3.5          # conservative estimate for English text
MAX_RESULTS = 5
_HIDDEN = re.compile(r"[\u0000-\u001f\u007f-\u009f​-‏‪-‮⁠-⁤﻿]")


@dataclass(frozen=True)
class Snippet:
    title: str
    body: str
    url: str = ""


def sanitize(text: str) -> str:
    text = unicodedata.normalize("NFKC", str(text))
    text = _HIDDEN.sub(" ", text)
    text = text.replace("<", " ").replace(">", " ")   # cannot close our tags
    text = re.sub(r"https?://\S+", "", text)           # URLs are noise in speech
    return re.sub(r"\s+", " ", text).strip()


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[:max(0, limit - 1)]
    cut = cut.rsplit(" ", 1)[0] if " " in cut else cut
    return cut.rstrip(" ,;:-") + "…"


def _domain(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return sanitize(host.removeprefix("www."))


def build_context(snippets: list[Snippet], max_tokens: int = MAX_TOKENS) -> str:
    """Numbered, single-line entries sharing a ~max_tokens budget."""
    snippets = [s for s in snippets if sanitize(s.body) or sanitize(s.title)]
    snippets = snippets[:MAX_RESULTS]
    if not snippets:
        return ""
    budget = int(max_tokens * CHARS_PER_TOKEN)
    each = budget // len(snippets)
    lines = []
    for n, s in enumerate(snippets, 1):
        title, body = sanitize(s.title), sanitize(s.body)
        source = _domain(s.url)
        head = _clip(title, max(20, each // 4))
        text = f"[{n}] {head}: {_clip(body, max(40, each - len(head) - 20))}"
        if source:
            text += f" ({source})"
        lines.append(text)
    return "\n".join(lines)
