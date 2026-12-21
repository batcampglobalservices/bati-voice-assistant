"""Standby: Bati waits for the wake word with the window tucked away in the tray.

* When the wake word is heard the window may pop up (setting), without taking
  focus, and it goes away again when the conversation ends.
* It only hides a window *it* showed. A window you opened yourself stays.
* Without a tray there is nothing to come back from, so nothing ever hides.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, QSettings

KEY_SHOW_ON_WAKE = "standby/show_on_wake"


class StandbyController(QObject):
    def __init__(self, window, settings: QSettings, has_tray: bool) -> None:
        super().__init__()
        self._window = window
        self._settings = settings
        self._has_tray = has_tray
        self._wake_on = False
        self._shown_by_wake = False

    @property
    def show_on_wake(self) -> bool:
        return self._settings.value(KEY_SHOW_ON_WAKE, True, type=bool)

    def set_show_on_wake(self, value: bool) -> None:
        self._settings.setValue(KEY_SHOW_ON_WAKE, value)

    # ---- event slots -----------------------------------------------------
    def on_wake_changed(self, enabled: bool, _phrase: str = "") -> None:
        self._wake_on = enabled

    def on_woke(self) -> None:
        if (self._has_tray and self.show_on_wake and not self._window.isVisible()):
            self._window.show_without_focus()
            self._shown_by_wake = True

    def on_session(self, active: bool) -> None:
        if active or not self._shown_by_wake:
            return
        self._shown_by_wake = False
        if self._wake_on and self._has_tray:
            self._window.hide()               # back to standby

    def user_took_over(self) -> None:
        """The user interacted with the window: keep it open."""
        self._shown_by_wake = False
