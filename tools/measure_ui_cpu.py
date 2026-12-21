"""Measure the UI's own CPU use (% of one core) per state. No models loaded.

Run from the project root:  python -m tools.measure_ui_cpu
"""
import math
import sys
import threading
import time

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication

import levels
from core.events import Status
from gui.animator import Animator
from gui.theme import STYLESHEET
from gui.window import MainWindow

SECONDS = 12


STAGES = [
    ("STANDBY (idle, visible)", Status.IDLE, True),
    ("LISTENING (reacting to mic)", Status.LISTENING, True),
    ("PROCESSING (scan + cursor)", Status.THINKING, True),
    ("HIDDEN to tray", Status.IDLE, False),
]


def run_stages(app: QApplication, w: MainWindow) -> None:
    """Real event loop (no polling), so the numbers are honest."""
    state = {"i": -1, "c0": 0.0, "t0": 0.0}

    def begin_next() -> None:
        i = state["i"]
        if i >= 0:
            cpu = (time.process_time() - state["c0"]) / (time.time() - state["t0"]) * 100
            print(f"{STAGES[i][0]:34} {cpu:5.1f}% of one core", flush=True)
        i += 1
        state["i"] = i
        if i >= len(STAGES):
            app.quit()
            return
        _, status, visible = STAGES[i]
        w.set_status(status)
        w.show() if visible else w.hide()
        QTimer.singleShot(1500, start_clock)      # settle, then measure

    def start_clock() -> None:
        state["c0"], state["t0"] = time.process_time(), time.time()
        QTimer.singleShot(SECONDS * 1000, begin_next)

    begin_next()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLESHEET)
    anim = Animator(app)
    w = MainWindow(False, anim, QSettings("bati-test", "bati-test"))
    w.show()
    w._boot.skip()
    for who, text in (("user", "What is the capital of France?"),
                      ("bati", "The capital of France is Paris, a city on the river Seine."),
                      ("user", "And how many people live there?"),
                      ("bati", "About two million people live in the city itself.")):
        w.add_message(who, text, False)

    def feed() -> None:       # stand-in for the mic/output level writers
        t0 = time.time()
        while True:
            levels.mic.set(0.5 + 0.4 * math.sin((time.time() - t0) * 7))
            time.sleep(0.02)
    threading.Thread(target=feed, daemon=True).start()
    QTimer.singleShot(3000, lambda: run_stages(app, w))
    app.exec()
