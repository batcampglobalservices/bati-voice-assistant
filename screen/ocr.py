"""Text recognition with RapidOCR (ONNX, CPU, offline). Loaded on first use."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from screen.types import ScreenFailed

MIN_CONFIDENCE = 0.5
Box = tuple[list[list[float]], str, float]      # (4 corner points, text, confidence)


def group_lines(boxes: list[Box]) -> list[str]:
    """Boxes (any order) -> text lines in reading order: top to bottom, and
    left to right within a line."""
    items = []
    for corners, text, conf in boxes:
        if float(conf) < MIN_CONFIDENCE or not str(text).strip():
            continue
        ys = [p[1] for p in corners]
        xs = [p[0] for p in corners]
        items.append({"y": (min(ys) + max(ys)) / 2, "h": max(1.0, max(ys) - min(ys)),
                      "x": min(xs), "text": str(text).strip()})
    items.sort(key=lambda i: i["y"])
    lines: list[list[dict]] = []
    for it in items:
        if lines and abs(it["y"] - lines[-1][0]["y"]) <= 0.6 * max(it["h"], lines[-1][0]["h"]):
            lines[-1].append(it)
        else:
            lines.append([it])
    return ["  ".join(i["text"] for i in sorted(line, key=lambda i: i["x"])) for line in lines]


class OcrEngine:
    def __init__(self, factory: Callable[[], Callable] | None = None) -> None:
        self._factory = factory
        self._engine: Callable | None = None

    def _load(self) -> Callable:
        if self._engine is None:
            try:
                if self._factory:
                    self._engine = self._factory()
                else:
                    from rapidocr_onnxruntime import RapidOCR
                    self._engine = RapidOCR()
            except ImportError as exc:
                raise ScreenFailed("Screen reading isn't installed. "
                                   "Install rapidocr-onnxruntime.") from exc
        return self._engine

    def read(self, image: Path) -> list[str]:
        result = self._load()(str(image))
        boxes = result[0] if isinstance(result, tuple) else result
        return group_lines(list(boxes or []))
