"""OCR lines -> the short, inert text block the model gets."""
from __future__ import annotations

from lookup.untrusted import sanitize
from screen.redact import redact

SEPARATOR = " | "


def prepare(lines: list[str], limit: int) -> str:
    """Redact, sanitize (screen text is untrusted: no angle brackets, control
    characters or URLs) and clip to `limit` characters. Lines are joined with
    ' | ' so the model can still tell them apart."""
    cleaned = []
    for line in lines:
        line = sanitize(redact(line))
        if len(line) >= 2:                 # single stray glyphs are OCR noise
            cleaned.append(line)
    text = SEPARATOR.join(cleaned)
    if len(text) <= limit:
        return text
    cut = text[:max(0, limit - 1)]
    cut = cut.rsplit(" ", 1)[0] if " " in cut else cut
    return cut.rstrip(" |,;:-") + "…"
