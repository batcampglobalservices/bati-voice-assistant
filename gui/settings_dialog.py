"""Settings: wake word sensitivity, standby behaviour, start at login."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QLabel, QPushButton,
                               QSlider, QVBoxLayout)

from gui.theme import mono

# Sensitivity 2..8 on the slider; threshold = 1 - sensitivity/10 (5 -> 0.50, the default).
MIN_SENS, MAX_SENS = 2, 8

_STYLE = """
QSlider::groove:horizontal { height: 1px; background: #8a8a8a; }
QSlider::handle:horizontal { background: #fff; width: 10px; height: 18px; margin: -9px 0; border-radius: 0; }
QSlider::sub-page:horizontal { background: #fff; }
QCheckBox { spacing: 10px; color: #d6d6d6; }
QCheckBox::indicator { width: 14px; height: 14px; border: 1px solid #8a8a8a; background: #000; }
QCheckBox::indicator:checked { background: #fff; border-color: #fff; }
QPushButton { border: 1px solid #4a4a4a; border-radius: 0; padding: 5px 14px; color: #d6d6d6; background: #000; }
QPushButton:hover { color: #fff; border-color: #fff; }
"""


def sensitivity_to_threshold(sensitivity: int) -> float:
    return round(1.0 - max(MIN_SENS, min(MAX_SENS, sensitivity)) / 10.0, 2)


def threshold_to_sensitivity(threshold: float) -> int:
    return max(MIN_SENS, min(MAX_SENS, round((1.0 - threshold) * 10)))


class SettingsDialog(QDialog):
    threshold_changed = Signal(float)
    show_on_wake_changed = Signal(bool)
    autostart_changed = Signal(bool)

    def __init__(self, threshold: float, show_on_wake: bool, autostart: bool,
                 phrase: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("BATI // SETTINGS")
        self.setStyleSheet(_STYLE)
        self.resize(420, 330)

        def caption(text: str) -> QLabel:
            label = QLabel(text)
            label.setFont(mono(10, spacing=3))
            label.setStyleSheet("color: #8a8a8a;")
            return label

        self._phrase = QLabel("")
        self._phrase.setFont(mono(12))
        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setRange(MIN_SENS, MAX_SENS)
        self._slider.setValue(threshold_to_sensitivity(threshold))
        self._slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._readout = QLabel("")
        self._readout.setFont(mono(12))
        hint = QLabel("HIGHER WAKES MORE EASILY, BUT FALSE WAKES BECOME MORE LIKELY.")
        hint.setFont(mono(10))
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #8a8a8a;")

        self._show = QCheckBox("SHOW THE WINDOW WHEN BATI WAKES")
        self._show.setChecked(show_on_wake)
        self._login = QCheckBox("START BATI AT LOGIN (STANDBY IN THE TRAY)")
        self._login.setChecked(autostart)
        for box in (self._show, self._login):
            box.setFont(mono(11))
            box.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        close = QPushButton("CLOSE")
        close.setFont(mono(10, spacing=2))
        close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        close.clicked.connect(self.close)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(close)

        col = QVBoxLayout(self)
        col.setContentsMargins(20, 18, 20, 16)
        col.setSpacing(10)
        col.addWidget(caption("// WAKE WORD"))
        col.addWidget(self._phrase)
        col.addWidget(self._slider)
        col.addWidget(self._readout)
        col.addWidget(hint)
        col.addSpacing(12)
        col.addWidget(caption("// STANDBY"))
        col.addWidget(self._show)
        col.addWidget(self._login)
        col.addStretch(1)
        col.addLayout(row)

        self.set_phrase(phrase)
        self._update_readout()
        self._slider.valueChanged.connect(self._on_slider)
        self._show.toggled.connect(self.show_on_wake_changed)
        self._login.toggled.connect(self.autostart_changed)

    def set_phrase(self, phrase: str) -> None:
        self._phrase.setText(f"SAY “{phrase.upper()}”" if phrase else "WAKE WORD NOT LOADED YET")

    @property
    def threshold(self) -> float:
        return sensitivity_to_threshold(self._slider.value())

    def _update_readout(self) -> None:
        self._readout.setText(f"SENSITIVITY {self._slider.value()} / 10   ·   THRESHOLD {self.threshold:.2f}")

    def _on_slider(self, _value: int) -> None:
        self._update_readout()
        self.threshold_changed.emit(self.threshold)
