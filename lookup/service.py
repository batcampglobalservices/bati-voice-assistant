"""Runs an Intent. The only module that touches clock, weather and web."""
from __future__ import annotations

from lookup import clock, weather, web
from lookup.types import Intent, LookupFailed, LookupResult
from lookup.untrusted import build_context


def run(intent: Intent) -> LookupResult:
    if intent.kind in ("time", "date"):
        return LookupResult(spoken=clock.answer(intent))
    if intent.kind == "weather":
        return LookupResult(spoken=weather.answer(intent))
    context = build_context(web.search(intent.query, intent.news))
    if not context:
        raise LookupFailed("I couldn't find anything on that.")
    return LookupResult(context=context)
