"""The fact store: a small JSON file the user can read, edit or delete.

Thread-safe (the voice thread writes, the UI thread reads). Writes are atomic
and the file is private to the user (mode 0600). A corrupt file is set aside
as memory.json.bad and Bati starts with an empty memory instead of crashing.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

MAX_FACTS = 50
MAX_FACT_CHARS = 200
VERSION = 1


class AddResult(str, Enum):
    ADDED = "added"
    DUPLICATE = "duplicate"
    FULL = "full"
    TOO_LONG = "too_long"
    EMPTY = "empty"


@dataclass(frozen=True)
class Fact:
    id: str
    text: str
    created: str   # ISO 8601, UTC


def default_path() -> Path:
    import config
    if config.MEMORY_FILE:
        return Path(config.MEMORY_FILE).expanduser()
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "bati" / "memory.json"


def clean(text: str) -> str:
    """One tidy line: collapsed whitespace, no angle brackets (they could fake
    prompt markup), first letter capitalised, no trailing full stop."""
    text = re.sub(r"[<>]", " ", text)
    text = re.sub(r"\s+", " ", text).strip().rstrip(".!? ").strip()
    return text[:1].upper() + text[1:]


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()


class MemoryStore:
    def __init__(self, path: Path | None = None, max_facts: int = MAX_FACTS) -> None:
        self.path = path or default_path()
        self._max = max_facts
        self._lock = threading.Lock()
        self._facts: list[Fact] = []
        self._listeners: list[Callable[[int], None]] = []
        self._load()

    # ---- reading --------------------------------------------------------
    def facts(self) -> list[Fact]:
        with self._lock:
            return list(self._facts)

    def texts(self) -> list[str]:
        return [f.text for f in self.facts()]

    def __len__(self) -> int:
        with self._lock:
            return len(self._facts)

    # ---- changing -------------------------------------------------------
    def add(self, text: str) -> AddResult:
        text = clean(text)
        if not text:
            return AddResult.EMPTY
        if len(text) > MAX_FACT_CHARS:
            return AddResult.TOO_LONG
        with self._lock:
            if any(_key(f.text) == _key(text) for f in self._facts):
                return AddResult.DUPLICATE
            if len(self._facts) >= self._max:
                return AddResult.FULL
            self._facts.append(Fact(uuid.uuid4().hex[:8], text,
                                    datetime.now(timezone.utc).isoformat(timespec="seconds")))
            self._save()
            count = len(self._facts)
        self._notify(count)
        return AddResult.ADDED

    def remove(self, fact_id: str) -> bool:
        with self._lock:
            kept = [f for f in self._facts if f.id != fact_id]
            if len(kept) == len(self._facts):
                return False
            self._facts = kept
            self._save()
            count = len(kept)
        self._notify(count)
        return True

    def clear(self) -> int:
        with self._lock:
            removed = len(self._facts)
            self._facts = []
            self._save()
        if removed:
            self._notify(0)
        return removed

    def on_change(self, listener: Callable[[int], None]) -> None:
        """listener(count) runs (on the changing thread) after every change."""
        self._listeners.append(listener)

    # ---- persistence ----------------------------------------------------
    def _notify(self, count: int) -> None:
        for listener in list(self._listeners):
            listener(count)

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self._facts = [Fact(str(f["id"]), clean(str(f["text"])), str(f.get("created", "")))
                           for f in raw["facts"] if clean(str(f["text"]))][: self._max]
        except FileNotFoundError:
            self._facts = []
        except (ValueError, KeyError, TypeError, OSError):
            try:   # keep the unreadable file for the user, start fresh
                self.path.replace(self.path.with_suffix(".json.bad"))
            except OSError:
                pass
            self._facts = []

    def _save(self) -> None:
        """Atomic write: temp file in the same folder, then rename over."""
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        payload = json.dumps({"version": VERSION, "facts": [asdict(f) for f in self._facts]},
                             indent=2, ensure_ascii=False)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".memory-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
