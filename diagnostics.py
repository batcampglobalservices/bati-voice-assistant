"""Crash and error log, so a failure leaves a trace instead of vanishing.

Writes ~/.local/share/bati/bati.log (kept small: rotated at 512 KB). Records
unhandled exceptions on any thread, hard crashes (via faulthandler) and
anything Bati reports as a failure. Never records what was said or heard.
"""
from __future__ import annotations

import faulthandler
import logging
import logging.handlers
import os
import sys
import threading
from pathlib import Path

_installed = False
log = logging.getLogger("bati")


def log_path() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "bati" / "bati.log"


def install(path: Path | None = None) -> Path:
    global _installed
    path = path or log_path()
    if _installed:
        return path
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    handler = logging.handlers.RotatingFileHandler(path, maxBytes=512_000, backupCount=1,
                                                   encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(threadName)s: %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    os.chmod(path, 0o600)

    faulthandler.enable(open(path, "a", encoding="utf-8"), all_threads=True)  # segfaults, aborts

    def on_exception(exc_type, exc, tb) -> None:
        log.critical("Unhandled exception", exc_info=(exc_type, exc, tb))
        sys.__excepthook__(exc_type, exc, tb)

    def on_thread_exception(args: threading.ExceptHookArgs) -> None:
        log.critical("Unhandled exception in thread %s", args.thread.name if args.thread else "?",
                     exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = on_exception
    threading.excepthook = on_thread_exception
    log.info("Bati started (python %s)", sys.version.split()[0])
    _installed = True
    return path
