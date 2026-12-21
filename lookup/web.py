"""Web search through the ddgs package (DuckDuckGo). Only the search terms
leave the machine."""
from __future__ import annotations

from lookup.types import LookupFailed
from lookup.untrusted import MAX_RESULTS, Snippet

_TIMEOUT = 8


def search(query: str, news: bool = False) -> list[Snippet]:
    from ddgs import DDGS   # lazy: nothing is imported while offline

    try:
        client = DDGS(timeout=_TIMEOUT)
        if news:
            rows = client.news(query, max_results=MAX_RESULTS)
            return [Snippet(r.get("title", ""), r.get("body", ""), r.get("url", ""))
                    for r in rows]
        rows = client.text(query, max_results=MAX_RESULTS)
        return [Snippet(r.get("title", ""), r.get("body", ""), r.get("href", ""))
                for r in rows]
    except Exception as exc:  # noqa: BLE001 - rate limits, timeouts, no network
        raise LookupFailed("I couldn't reach the web just now.") from exc
