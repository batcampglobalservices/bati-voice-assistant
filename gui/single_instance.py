"""Make a second launch raise the running window instead of opening another
(two instances would fight over the microphone)."""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

_NAME = "bati-assistant-single-instance"


def notify_running_instance() -> bool:
    """True if another instance is running (and was asked to show itself)."""
    sock = QLocalSocket()
    sock.connectToServer(_NAME)
    if not sock.waitForConnected(300):
        return False
    sock.write(b"show")
    sock.waitForBytesWritten(300)
    sock.disconnectFromServer()
    return True


class InstanceServer(QObject):
    show_requested = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        QLocalServer.removeServer(_NAME)  # clear a stale socket from a crash
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._on_connection)
        self._server.listen(_NAME)

    def _on_connection(self) -> None:
        conn = self._server.nextPendingConnection()
        if conn:
            conn.readyRead.connect(conn.deleteLater)
            self.show_requested.emit()
