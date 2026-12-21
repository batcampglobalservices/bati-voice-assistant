"""Blank out obvious secrets in OCR text before anything else touches it.

The text only ever goes to a local model and a local speaker, but Bati should
never read a password or card number out loud (or keep it in a prompt), just
because it happened to be on screen. This is best effort, not a guarantee:
the cleaner the screen, the better it works.
"""
from __future__ import annotations

import re

HIDDEN = "[hidden]"

_KEYWORD = (r"(?:pass(?:word|code|phrase)?|pwd|secret|token|api[ _-]?key|access[ _-]?key|"
            r"private[ _-]?key|seed phrase|recovery (?:code|key)|cvv|cvc|security code|pin|otp)")
_RULES: list[tuple[re.Pattern[str], str]] = [
    # PEM blocks
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)", re.S), HIDDEN),
    # "password: hunter2", "API key = abc", "password is x": explicit separator, hide any value
    (re.compile(rf"(?i)\b({_KEYWORD})\b(\s*(?::|=|\bis\b)\s*)(?!\[hidden\])(\S+)"), rf"\1\2{HIDDEN}"),
    # "PIN 4821": no separator, so only when the value has a digit or symbol
    # (leaves "password field is empty" alone)
    (re.compile(rf"(?i)\b({_KEYWORD})\b(\s+)(?!\[hidden\])(?=\S*\d|\S*[A-Za-z]\S*[@#$%^&*!?_+~\\/]|\S*[@#$%^&*!?_+~\\/]\S*[A-Za-z])(\S+)"), rf"\1\2{HIDDEN}"),
    # card numbers: 13-19 digits, optionally grouped by spaces or dashes
    (re.compile(r"\b\d(?:[ -]?\d){12,18}\b"), HIDDEN),
    # US social security numbers
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), HIDDEN),
    # well-known token prefixes
    (re.compile(r"\b(?:sk|pk|ghp|gho|ghs|xox[baprs]|AKIA|AIza)[-_]?[A-Za-z0-9_\-]{12,}\b"), HIDDEN),
    # long mixed letter+digit strings (keys, hashes, tokens)
    (re.compile(r"\b(?=[A-Za-z0-9_\-+/=]*\d)(?=[A-Za-z0-9_\-+/=]*[A-Za-z])[A-Za-z0-9_\-+/=]{28,}\b"), HIDDEN),
]


def redact(text: str) -> str:
    for pattern, replacement in _RULES:
        text = pattern.sub(replacement, text)
    return text
