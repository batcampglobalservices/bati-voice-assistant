"""Optional very subtle scanlines. Painted once into a cached pixmap, so the
overlay costs nothing per frame. Mouse events pass straight through."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

LINE_EVERY = 3     # px
ALPHA = 14         # 0-255; keep it faint


class ScanlineOverlay(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self._cache: QPixmap | None = None

    def paintEvent(self, event) -> None:  # noqa: N802
        if self._cache is None or self._cache.size() != self.size():
            pm = QPixmap(self.size())
            pm.fill(Qt.GlobalColor.transparent)
            q = QPainter(pm)
            q.setPen(QColor(255, 255, 255, ALPHA))
            for y in range(0, self.height(), LINE_EVERY):
                q.drawLine(0, y, self.width(), y)
            q.end()
            self._cache = pm
        p = QPainter(self)
        p.drawPixmap(0, 0, self._cache)
        p.end()
