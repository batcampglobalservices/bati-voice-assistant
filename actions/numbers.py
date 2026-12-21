"""Small helpers: spoken numbers and durations."""
from __future__ import annotations

import re

_UNITS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
          "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
          "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
          "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
         "eighty": 80, "ninety": 90}
_TENS_RE = "|".join(_TENS)
_UNITS_RE = "|".join(sorted(_UNITS, key=len, reverse=True))
# digits | "twenty", "twenty five" | "five" | "an" | "a"  (longest forms first)
NUMBER = (rf"\d+(?:\.\d+)?|(?:{_TENS_RE})(?:[ -](?:one|two|three|four|five|six|seven|eight|nine))?"
          rf"|{_UNITS_RE}|an|a")
_UNIT_SECONDS = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600}
DURATION_PART = re.compile(rf"\b(?P<n>{NUMBER})\s*(?P<unit>seconds?|secs?|minutes?|mins?|hours?|hrs?)\b",
                           re.IGNORECASE)


def to_number(word: str) -> float | None:
    """'25' -> 25, 'twenty five' -> 25, 'a' -> 1. None if not a number."""
    w = word.lower().strip().replace("-", " ")
    if re.fullmatch(r"\d+(?:\.\d+)?", w):
        return float(w)
    if w in ("a", "an"):
        return 1.0
    if w in _UNITS:
        return float(_UNITS[w])
    parts = w.split()
    if parts and parts[0] in _TENS:
        if len(parts) == 1:
            return float(_TENS[parts[0]])
        if len(parts) == 2 and parts[1] in _UNITS and 0 < _UNITS[parts[1]] < 10:
            return float(_TENS[parts[0]] + _UNITS[parts[1]])
    return None


def parse_duration(text: str) -> int | None:
    """'1 hour and 30 minutes' -> 5400 seconds; None if no duration found."""
    t = text.lower()
    if re.search(r"\bhalf (?:an|a) hour\b", t):
        return 1800
    total, found = 0.0, False
    for m in DURATION_PART.finditer(t):
        n = to_number(m.group("n"))
        if n is None:
            continue
        found = True
        total += n * _UNIT_SECONDS[m.group("unit").rstrip("s")]
    return round(total) if found else None


def spoken_duration(seconds: int) -> str:
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h} hour{'s' if h != 1 else ''}")
    if m:
        parts.append(f"{m} minute{'s' if m != 1 else ''}")
    if s and not h:
        parts.append(f"{s} second{'s' if s != 1 else ''}")
    return " ".join(parts) or "0 seconds"
