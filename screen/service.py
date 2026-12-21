"""Capture -> OCR -> redact/sanitize: the text block for one screen question."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import logging

import config
from screen import capture as _capture
from screen.ocr import OcrEngine
from screen.text import prepare
from screen.types import ScreenFailed

log = logging.getLogger("bati.screen")


class ScreenReader:
    def __init__(self, take: Callable[[], Path] = _capture.capture,
                 discard: Callable[[Path], bool] = _capture.discard,
                 ocr: Callable[[Path], list[str]] | None = None,
                 limit: int = config.SCREEN_CHARS) -> None:
        self._take, self._discard = take, discard
        self._ocr = ocr or OcrEngine().read
        self._limit = limit

    def read(self) -> str:
        """Returns the cleaned screen text. The screenshot is deleted before
        this returns, whether or not reading it worked."""
        path = self._take()
        try:
            lines = self._ocr(path)
        finally:
            if not self._discard(path):
                log.warning("screenshot was not deleted: %s", path)
        text = prepare(lines, self._limit)
        if not text:
            raise ScreenFailed("I couldn't find any readable text on the screen.")
        return text
