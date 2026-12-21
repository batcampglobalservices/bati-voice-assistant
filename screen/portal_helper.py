"""Ask the desktop's screenshot portal for ONE screenshot (a separate process).

Run as `python -m screen.portal_helper`. Prints the image path on success.
It lives in its own process so Qt (used only for D-Bus here) never touches the
headless core, and a portal hang can't freeze Bati: the caller just kills it.

Exit codes: 0 ok (path on stdout) | 2 denied or cancelled | 3 portal not
available | 4 timed out | 5 anything else.
"""
from __future__ import annotations

import os
import sys
import uuid
from urllib.parse import unquote, urlparse

SERVICE = "org.freedesktop.portal.Desktop"
OBJECT = "/org/freedesktop/portal/desktop"
SHOT = "org.freedesktop.portal.Screenshot"
REQUEST = "org.freedesktop.portal.Request"

OK, DENIED, UNAVAILABLE, TIMEOUT, OTHER = 0, 2, 3, 4, 5


def uri_to_path(uri: str) -> str:
    parsed = urlparse(uri)
    return unquote(parsed.path) if parsed.scheme == "file" else ""


def main(timeout_s: float = 60.0) -> int:
    from PySide6.QtCore import QCoreApplication, QObject, QTimer, Slot
    from PySide6.QtDBus import QDBus, QDBusConnection, QDBusMessage

    app = QCoreApplication.instance() or QCoreApplication(sys.argv[:1])
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        print("no session bus", file=sys.stderr)
        return UNAVAILABLE

    class Waiter(QObject):
        code = -1
        uri = ""

        @Slot("uint", "QVariantMap")
        def response(self, code, results) -> None:  # noqa: ANN001
            self.code = int(code)
            self.uri = str(results.get("uri", "")) if results else ""
            app.quit()

    waiter = Waiter()
    token = "bati" + uuid.uuid4().hex[:12]
    sender = bus.baseService().lstrip(":").replace(".", "_")
    path = f"{OBJECT}/request/{sender}/{token}"
    # Subscribe BEFORE calling, so a fast answer can't be missed.
    # ("1" is Qt's SLOT() prefix, required when connecting a D-Bus signal from Python)
    if not bus.connect(SERVICE, path, REQUEST, "Response", waiter, "1response(uint,QVariantMap)"):
        print("could not subscribe to the portal response", file=sys.stderr)
        return OTHER

    call = QDBusMessage.createMethodCall(SERVICE, OBJECT, SHOT, "Screenshot")
    call.setArguments(["", {"handle_token": token, "interactive": False, "modal": False}])
    reply = bus.call(call, QDBus.CallMode.Block, 10000)
    if reply.type() == QDBusMessage.MessageType.ErrorMessage:
        print(f"portal error: {reply.errorName()}: {reply.errorMessage()}", file=sys.stderr)
        return UNAVAILABLE

    QTimer.singleShot(int(timeout_s * 1000), app.quit)
    app.exec()
    if waiter.code == -1:
        return TIMEOUT
    if waiter.code != 0:
        return DENIED               # 1 = user cancelled/denied, 2 = other failure
    file = uri_to_path(waiter.uri)
    if not file or not os.path.isfile(file):
        return OTHER
    print(file)
    return OK


if __name__ == "__main__":
    sys.exit(main(float(sys.argv[1]) if len(sys.argv) > 1 else 60.0))
