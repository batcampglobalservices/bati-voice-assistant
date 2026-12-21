"""Keyword triggers: decide from the user's words whether a lookup is wanted.

Pure text matching. No network, no LLM, so it is instant and predictable.
"""
from __future__ import annotations

import re

from lookup.types import Intent

_TIME = re.compile(
    r"\bwhat(?:'s| is)? the time\b|\bwhat time is it\b|\bcurrent time\b"
    r"|\btell me the time\b|\btime (?:is it )?(?:right )?now\b")
_DATE = re.compile(
    r"\bwhat(?:'s| is)? the date\b|\bwhat day is (?:it|today)\b"
    r"|\btoday'?s date\b|\bwhat(?:'s| is) today'?s? date\b|\bwhat(?:'s| is) today\b"
    r"|\bwhat(?:'s| is) the day\b")
_WEATHER = re.compile(
    r"\bweather\b|\bforecast\b|\bhow (?:hot|cold|warm) is it\b"
    r"|\bis it (?:going to )?(?:rain|snow)\b|\bwill it (?:rain|snow)\b")
_NEWS = re.compile(r"\bnews\b|\bheadlines\b|\blatest\b")
_WEB = re.compile(
    r"\bsearch(?: the web| online| the internet)?(?: for)?\b|\blook up\b|\bgoogle\b"
    r"|\bprices?\b|\bstock\b|\bhow much (?:is|does|are|do)\b")
_TODAY = re.compile(r"\btoday\b")
_QUESTION = re.compile(r"\b(?:what|who|when|where|which|how|any|is there|tell me)\b")
_CITY = re.compile(
    r"\b(?:in|for|at)\s+([A-Za-z][A-Za-z .'-]{1,40}?)"
    r"(?=\s+(?:today|tomorrow|tonight|now|right now|this\b)|[?.!,]|$)")
_LEAD = re.compile(
    r"^(?:(?:hey |ok |okay )?bati[, ]*)?(?:can you |could you |please |will you )*"
    r"(?:search(?: the web| online| the internet)?(?: for)?|look up|google)\s+",
    re.IGNORECASE)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().replace("’", "'")).strip(" .!?,")


def _city(raw: str) -> str:
    m = _CITY.search(raw.strip())
    if not m:
        return ""
    city = m.group(1).strip(" .'-")
    # "in the morning" etc. are not places
    return "" if city.lower().split()[0] in {"the", "a", "an", "my", "this", "that"} else city


def classify(text: str) -> Intent | None:
    t = _norm(text)
    if _TIME.search(t):
        return Intent("time", "", needs_network=False)
    if _DATE.search(t):
        return Intent("date", "", needs_network=False)
    if _WEATHER.search(t):
        return Intent("weather", _city(text), needs_network=True,
                      tomorrow="tomorrow" in t)
    if _WEB.search(t) or _NEWS.search(t) or (_TODAY.search(t) and _QUESTION.search(t)):
        query = _LEAD.sub("", text.strip()).strip(" .!?") or text.strip()
        return Intent("web", query, needs_network=True, news=bool(_NEWS.search(t)))
    return None
