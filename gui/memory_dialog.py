"""A small window listing what Bati remembers, with delete buttons."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QPushButton, QVBoxLayout)

from gui.theme import mono
from memory.store import MemoryStore

_BTN = ("QPushButton { border: 1px solid #4a4a4a; border-radius: 0; padding: 5px 10px; "
        "color: #d6d6d6; background: #000; } "
        "QPushButton:hover { color: #fff; border-color: #fff; } "
        "QPushButton:disabled { color: #4a4a4a; border-color: #242424; }")
_BTN_ARMED = ("QPushButton { border: 1px solid #fff; border-radius: 0; padding: 5px 10px; "
              "color: #000; background: #fff; }")
_LIST = ("QListWidget { border: 1px solid #4a4a4a; background: #000; outline: 0; padding: 4px; } "
         "QListWidget::item { padding: 6px 4px; color: #d6d6d6; } "
         "QListWidget::item:selected { background: #fff; color: #000; }")


class MemoryDialog(QDialog):
    def __init__(self, store: MemoryStore, parent=None) -> None:
        super().__init__(parent)
        self._store = store
        self.setWindowTitle("BATI // MEMORY")
        self.resize(420, 400)

        caption = QLabel("// MEMORY")
        caption.setFont(mono(10, spacing=3))
        caption.setStyleSheet("color: #8a8a8a;")
        self._hint = QLabel("")
        self._hint.setWordWrap(True)
        self._hint.setFont(mono(11))
        self._hint.setStyleSheet("color: #8a8a8a;")

        self._list = QListWidget()
        self._list.setFont(mono(12))
        self._list.setStyleSheet(_LIST)
        self._list.setWordWrap(True)
        self._list.itemSelectionChanged.connect(self._refresh_buttons)

        self._forget = QPushButton("FORGET SELECTED")
        self._all = QPushButton("FORGET ALL")
        close = QPushButton("CLOSE")
        for b in (self._forget, self._all, close):
            b.setFont(mono(10, spacing=2))
            b.setStyleSheet(_BTN)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._forget.clicked.connect(self._forget_selected)
        self._all.clicked.connect(self._forget_all)
        close.clicked.connect(self.close)
        self._armed = False

        row = QHBoxLayout()
        row.addWidget(self._forget)
        row.addWidget(self._all)
        row.addStretch(1)
        row.addWidget(close)
        col = QVBoxLayout(self)
        col.setContentsMargins(18, 16, 18, 16)
        col.setSpacing(10)
        col.addWidget(caption)
        col.addWidget(self._hint)
        col.addWidget(self._list, 1)
        col.addLayout(row)
        self.refresh()

    def refresh(self) -> None:
        """Reload from the store (also called when memory changes by voice)."""
        self._list.clear()
        for fact in self._store.facts():
            item = QListWidgetItem(fact.text)
            item.setData(Qt.ItemDataRole.UserRole, fact.id)
            self._list.addItem(item)
        self._hint.setText("" if self._list.count() else
                           "NOTHING YET. SAY “REMEMBER THAT …” TO ADD SOMETHING.")
        self._disarm()
        self._refresh_buttons()

    def _refresh_buttons(self) -> None:
        self._forget.setEnabled(bool(self._list.selectedItems()))
        self._all.setEnabled(self._list.count() > 0)

    def _forget_selected(self) -> None:
        ids = [i.data(Qt.ItemDataRole.UserRole) for i in self._list.selectedItems()]
        for fact_id in ids:      # collect first: each removal refreshes the list
            self._store.remove(fact_id)
        self.refresh()

    def _forget_all(self) -> None:
        if not self._armed:                       # first click arms, second confirms
            self._armed = True
            self._all.setText("CONFIRM: FORGET ALL")
            self._all.setStyleSheet(_BTN_ARMED)
            return
        self._store.clear()
        self.refresh()

    def _disarm(self) -> None:
        self._armed = False
        self._all.setText("FORGET ALL")
        self._all.setStyleSheet(_BTN)

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._disarm()
