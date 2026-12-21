"""Does the user's own sentence ask Bati to look at the screen?

Deliberately narrow: ordinary talk that merely contains the word "screen"
("screen time", "lock the screen", "what's the screen resolution") must never
cause a capture.
"""
from __future__ import annotations

import re

_PREFIX = r"^(?:(?:hey )?bati[, ]+)?(?:(?:please|can you|could you|would you|will you|go ahead and)[, ]+)*"
_NOT_NOUN = r"(?!\s*(?:time|saver|resolution|brightness|size|lock|locker|share|sharing|record|recording|reader|protector|capture|shot|off|on)\b)"
_SCREEN = r"(?:my |the |this |our )?(?:screen|display|monitor|desktop)\b" + _NOT_NOUN
_THING = r"(?:this|that|the|my) (?:page|window|tab|error|message|dialog|popup|email|article|document|website|site|text|notification)\b"

_PATTERNS = [re.compile(p) for p in (
    # "what's on my screen", "what is on screen", "what do you see on my screen"
    _PREFIX + r"(?:what'?s|what is|what are|what do you see|tell me what'?s)\b.*\bon (?:" + _SCREEN + r"|screen\b)",
    # "read my screen", "look at my screen", "describe the screen", "summarize my screen"
    _PREFIX + r"(?:read|look at|look on|check|describe|summari[sz]e|explain|scan|translate|see)\b(?: out)?(?: to me)? ?(?:what'?s on )?" + _SCREEN,
    # "what am I looking at", "can you see my screen"
    _PREFIX + r"what am i (?:looking at|seeing)\b",
    _PREFIX + r"(?:do you |can you )?see " + _SCREEN,
    # "read this page", "summarize this article", "explain this error", "what does this error say"
    _PREFIX + r"(?:read|summari[sz]e|explain|translate|describe|what'?s|what is)\b(?: out)?(?: to me)? ?" + _THING,
    _PREFIX + r"what does (?:" + _THING + r"|this|it) say\b.*\b(?:on (?:my |the )?screen)?",
    _PREFIX + r"what(?:'s| is) (?:the )?(?:error|problem|message) (?:on|in) (?:my |the )?(?:screen|window|terminal)\b",
)]
# the bare "what does it say" is too common in ordinary talk: require a screen word
_NEEDS_SCREEN_WORD = re.compile(r"what does (?:this|it) say")


def wants_screen(text: str) -> bool:
    t = re.sub(r"[^\w' ]+", " ", text.lower())
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return False
    if _NEEDS_SCREEN_WORD.search(t) and not re.search(r"\b(?:screen|window|page|error|tab)\b", t):
        return False
    return any(p.search(t) for p in _PATTERNS)
