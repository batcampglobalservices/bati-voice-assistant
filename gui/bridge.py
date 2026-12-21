"""Carries core events from worker threads onto the Qt main thread."""
from PySide6.QtCore import QObject, Signal

from core.events import (Event, Failure, Message, SessionChanged, Status,
                         StatusChanged, WakeChanged, MemoryChanged, ActionsChanged, ScreenChanged, WakeHeard)


class EventBridge(QObject):
    status = Signal(object)         # Status
    session = Signal(bool)          # active
    message = Signal(str, str, bool, bool, float)  # role, text, append, replace, seconds
    failure = Signal(str)
    wake = Signal(bool, str)        # enabled, phrase
    memory = Signal(int)            # number of remembered facts
    actions = Signal(bool)          # voice actions enabled
    woke = Signal()                 # the wake word was heard
    screen = Signal(bool)           # screen reading enabled

    def __call__(self, event: Event) -> None:
        """Assistant listener; runs on a worker thread. Signals are queued."""
        match event:
            case StatusChanged(status):
                self.status.emit(status)
            case SessionChanged(active):
                self.session.emit(active)
            case Message(role, text, append, replace, seconds):
                self.message.emit(role, text, append, replace, seconds)
            case WakeHeard():
                self.woke.emit()
            case ScreenChanged(enabled):
                self.screen.emit(enabled)
            case ActionsChanged(enabled):
                self.actions.emit(enabled)
            case MemoryChanged(count):
                self.memory.emit(count)
            case WakeChanged(enabled, phrase):
                self.wake.emit(enabled, phrase)
            case Failure(message):
                self.failure.emit(message)
