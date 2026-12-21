"""System tray icon with status colour and a small menu."""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from core.events import Status
from gui.icons import tray_icon
from gui.theme import STATUS_TEXT


class TrayController(QObject):
    toggle_window = Signal()
    toggle_listening = Signal()
    toggle_pet = Signal()
    toggle_wake = Signal()
    quit_requested = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._tray = QSystemTrayIcon(tray_icon(), self)
        self._tray.setToolTip("Bati")
        self._status, self._wake_on, self._phrase = Status.LOADING, False, ""

        menu = QMenu()
        show = QAction("Show / Hide", menu)
        show.triggered.connect(self.toggle_window)
        self._listen = QAction("Start listening", menu)
        self._listen.triggered.connect(self.toggle_listening)
        self._wake = QAction("Wake (listen for wake word)", menu)
        self._wake.triggered.connect(self.toggle_wake)
        self._pet = QAction("Hide pet", menu)
        self._pet.triggered.connect(self.toggle_pet)
        quit_ = QAction("Quit", menu)
        quit_.triggered.connect(self.quit_requested)
        menu.addAction(show)
        menu.addAction(self._listen)
        menu.addAction(self._wake)
        menu.addAction(self._pet)
        menu.addSeparator()
        menu.addAction(quit_)
        self._menu = menu  # keep a reference: the tray does not own it
        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._on_activated)
        self._tray.show()

    @staticmethod
    def available() -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable()

    def set_status(self, status: Status) -> None:
        self._status = status
        self._refresh_tooltip()

    def _refresh_tooltip(self) -> None:
        standby = self._wake_on and self._status == Status.IDLE
        hint = f" · say “{self._phrase}”" if standby and self._phrase else ""
        self._tray.setToolTip(f"BATI // {STATUS_TEXT[self._status]}{hint}")

    def set_session_active(self, active: bool) -> None:
        self._listen.setText("Stop listening" if active else "Start listening")

    def set_wake(self, enabled: bool, phrase: str = "") -> None:
        self._wake_on, self._phrase = enabled, phrase
        self._wake.setText("Sleep (stop listening for wake word)" if enabled
                           else "Wake (listen for wake word)")
        self._refresh_tooltip()

    def set_pet_visible(self, visible: bool) -> None:
        self._pet.setText("Hide pet" if visible else "Show pet")

    def notify(self, text: str) -> None:
        self._tray.showMessage("Bati", text, QSystemTrayIcon.MessageIcon.Information, 4000)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.toggle_window.emit()

    def hide(self) -> None:
        self._tray.hide()
