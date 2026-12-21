"""Voice commands for memory: remember, recall, forget.

Plain pattern matching on what the user said. The LLM never decides what gets
stored or deleted, and neither does web text, so a poisoned search result or a
confused model cannot write to (or wipe) the memory.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from memory.store import MAX_FACT_CHARS, AddResult, Fact, MemoryStore

_PREFIX = r"^(?:(?:hey |ok |okay )?bati[, ]+)?(?:(?:please|can you|could you|will you|would you)[, ]+)*"

_RECALL = re.compile(
    _PREFIX + r"(?:what (?:do|did) you (?:remember|know about me)|what(?:'s| is) in your memory"
    r"|what have i (?:told|asked) you(?: to remember)?|(?:list|read) (?:your |my )?(?:memories|notes)"
    r"|do you remember anything|what (?:things )?(?:am i|have i been) (?:asked|telling)"
    r"|tell me what you remember)\b", re.IGNORECASE)
_CLEAR = re.compile(
    _PREFIX + r"(?:forget (?:everything|all(?: of it| of that)?|all (?:of )?(?:it|that))"
    r"|(?:clear|wipe|erase|reset) (?:all )?(?:of )?(?:your |my )?(?:memory|memories|notes))\b",
    re.IGNORECASE)
_FORGET = re.compile(
    _PREFIX + r"(?:forget|delete)(?P<anchor> about| that| the (?:fact|note|memory)(?: that| about)?)?"
    r"\s*(?P<arg>.*)$", re.IGNORECASE)
_REMEMBER = re.compile(
    _PREFIX + r"(?:remember(?: that)?|(?:make a )?note (?:that|of)|keep in mind(?: that)?"
    r"|don'?t forget(?: that)?)\s+(.+)$", re.IGNORECASE)
_YES = re.compile(r"^(?:yes|yeah|yep|yup|sure|confirm|do it|go ahead|please do|yes please|affirmative)\b",
                  re.IGNORECASE)
_NO = re.compile(r"^(?:no|nope|nah|cancel|don'?t|never ?mind|stop)\b", re.IGNORECASE)
_SECRET = re.compile(
    r"\b(?:password|passcode|passphrase|pin(?: code| number)?|cvv|credit card|card number"
    r"|social security|ssn|api key|secret key|private key|access token|recovery code)\b",
    re.IGNORECASE)
_STOP = {"the", "a", "an", "about", "that", "this", "it", "my", "me", "i", "you", "is", "are",
         "was", "of", "to", "told", "said", "thing", "things", "memory", "note", "fact", "and"}
LIST_LIMIT = 5


@dataclass(frozen=True)
class Command:
    kind: str          # "remember" | "recall" | "forget" | "clear"
    arg: str = ""
    anchored: bool = True   # forget: "forget about/that ..." vs a bare "forget ..."


def parse(text: str) -> Command | None:
    t = re.sub(r"\s+", " ", text.replace("’", "'")).strip().rstrip(".!?, ")
    if _RECALL.search(t):
        return Command("recall")
    if _CLEAR.search(t):
        return Command("clear")
    if m := _FORGET.search(t):
        return Command("forget", m.group("arg").strip(), anchored=bool(m.group("anchor")))
    if m := _REMEMBER.search(t):
        arg = m.group(1).strip()
        if len(arg.split()) >= 2:          # "remember me" is not a fact
            return Command("remember", arg)
    return None


def _words(text: str) -> set[str]:
    return {w.rstrip("s") if len(w) > 3 else w
            for w in re.findall(r"[a-z0-9']+", text.lower()) if w not in _STOP}


def find_matches(facts: list[Fact], query: str) -> list[Fact]:
    """Facts containing every meaningful word of the query."""
    wanted = _words(query)
    return [f for f in facts if wanted and wanted <= _words(f.text)]


class MemoryCommands:
    """Turns a spoken command into a store change plus a spoken answer."""

    def __init__(self, store: MemoryStore) -> None:
        self._store = store
        self._confirm_clear = False

    def reset(self) -> None:
        """Drop any half-finished confirmation (a session ended or began)."""
        self._confirm_clear = False

    def handle(self, text: str) -> str | None:
        """Spoken reply if this was a memory command, else None."""
        if self._confirm_clear:
            self._confirm_clear = False
            t = text.strip().rstrip(".!? ")
            if _YES.match(t):
                n = self._store.clear()
                return "Done. I've forgotten everything." if n else "There was nothing to forget."
            if _NO.match(t):
                return "Okay, I'll keep everything."
            # anything else is a new request; fall through
        cmd = parse(text)
        if cmd is None:
            return None
        return getattr(self, f"_{cmd.kind}")(cmd)

    def _remember(self, cmd: Command) -> str:
        arg = cmd.arg
        if _SECRET.search(arg):
            return ("I'd rather not store passwords or card numbers. "
                    "A password manager is a safer place for those.")
        result = self._store.add(arg)
        return {
            AddResult.ADDED: "Okay, I'll remember that.",
            AddResult.DUPLICATE: "I already know that.",
            AddResult.TOO_LONG: f"That's a bit long. Can you say it in under {MAX_FACT_CHARS} characters?",
            AddResult.FULL: "My memory is full. Ask me to forget something first.",
            AddResult.EMPTY: "I didn't catch what to remember.",
        }[result]

    def _recall(self, _cmd: Command) -> str:
        facts = self._store.facts()
        if not facts:
            return "I don't have anything remembered yet."
        shown = [f.text for f in facts[-LIST_LIMIT:]]
        more = len(facts) - len(shown)
        spoken = "You told me: " + ". ".join(shown) + "."
        return spoken + (f" And {more} more." if more else "")

    def _forget(self, cmd: Command) -> str | None:
        facts = self._store.facts()
        if not _words(cmd.arg):
            # "forget that" removes the latest note; a bare "forget it" is just
            # everyday speech ("forget it, never mind") and is left alone
            if not cmd.anchored or cmd.arg.lower().strip() == "it" or not facts:
                return None
            target = facts[-1]
            self._store.remove(target.id)
            return f"Okay, I've forgotten: {target.text}."
        matches = find_matches(facts, cmd.arg)
        if not matches:
            return "I don't have anything remembered about that." if cmd.anchored and facts else None
        if len(matches) > 1:
            return (f"That matches {len(matches)} things I remember. "
                    "Be more specific, or say forget everything.")
        self._store.remove(matches[0].id)
        return f"Okay, I've forgotten: {matches[0].text}."

    def _clear(self, _cmd: Command) -> str:
        n = len(self._store)
        if n == 0:
            return "I don't have anything remembered yet."
        self._confirm_clear = True
        return f"Do you want me to forget all {n} things I remember? Say yes to confirm."
