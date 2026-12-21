"""Wires the headless Assistant to the window and tray."""
from __future__ import annotations

import signal
import sys

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

import config
import diagnostics
from actions.builtin import build_router
from actions.timers import TimerService
from core.assistant import Assistant
from gui import platform_select
from gui.bridge import EventBridge
from gui import autostart
from gui.animator import Animator
from gui.icons import app_icon
from gui.memory_dialog import MemoryDialog
from gui.pet_window import PetWindow
from gui.settings_dialog import SettingsDialog
from gui.standby import StandbyController
from gui.single_instance import InstanceServer, notify_running_instance
from gui.theme import STYLESHEET
from gui.tray import TrayController
from gui.window import MainWindow
from memory.store import MemoryStore


def main() -> int:
    diagnostics.install()
    choice = platform_select.apply()   # must run before the QApplication exists
    QGuiApplication.setDesktopFileName("bati")  # matches bati.desktop on Wayland
    app = QApplication(sys.argv)
    app.setApplicationName("bati")     # also the X11 window class (StartupWMClass)
    app.setApplicationDisplayName("Bati")
    app.setStyleSheet(STYLESHEET)
    app.setWindowIcon(app_icon())
    app.setQuitOnLastWindowClosed(False)

    if notify_running_instance():
        return 0
    instance = InstanceServer(app)

    has_tray = TrayController.available()
    animator = Animator(app)
    settings = QSettings("bati", "bati")
    memory = MemoryStore() if config.MEMORY else None
    timers = TimerService()
    router = build_router(timers) if config.ACTIONS else None
    window = MainWindow(has_tray, animator, settings, has_pet=config.PET,
                        has_memory=memory is not None, has_actions=router is not None,
                        has_screen=config.SCREEN)
    tray = TrayController(app) if has_tray else None
    pet = PetWindow(animator, settings) if config.PET else None

    bridge = EventBridge()
    assistant = Assistant(bridge, memory=memory, actions=router)
    timers.set_callback(assistant.announce)

    bridge.status.connect(window.set_status)
    bridge.session.connect(window.set_session_active)
    bridge.message.connect(window.add_message)
    bridge.failure.connect(window.show_error)
    bridge.failure.connect(lambda text: diagnostics.log.error("Failure: %s", text))
    bridge.wake.connect(window.set_wake)

    standby = StandbyController(window, settings, has_tray)
    bridge.wake.connect(standby.on_wake_changed)
    bridge.woke.connect(standby.on_woke)
    bridge.session.connect(standby.on_session)
    window.mic_clicked.connect(standby.user_took_over)

    wake_phrase = {"value": ""}
    bridge.wake.connect(lambda _on, phrase: wake_phrase.update(value=phrase) if phrase else None)
    saved_threshold = settings.value("wake/threshold", config.WAKE_THRESHOLD, type=float)
    assistant.set_wake_threshold(saved_threshold)

    def show_settings() -> None:
        dlg = SettingsDialog(settings.value("wake/threshold", config.WAKE_THRESHOLD, type=float),
                             standby.show_on_wake, autostart.is_enabled(),
                             wake_phrase["value"], window)
        dlg.threshold_changed.connect(lambda v: (settings.setValue("wake/threshold", v),
                                                 assistant.set_wake_threshold(v)))
        dlg.show_on_wake_changed.connect(standby.set_show_on_wake)
        dlg.autostart_changed.connect(lambda on: autostart.enable() if on else autostart.disable())
        dlg.show()

    window.settings_requested.connect(show_settings)
    if router is not None:
        bridge.actions.connect(window.set_actions)

        def set_actions(enabled: bool) -> None:
            settings.setValue("actions/enabled", enabled)
            assistant.set_actions(enabled)

        window.actions_toggled.connect(set_actions)
    if config.SCREEN:
        bridge.screen.connect(window.set_screen)

        def set_screen(enabled: bool) -> None:
            settings.setValue("screen/enabled", enabled)
            assistant.set_screen(enabled)

        window.screen_toggled.connect(set_screen)
    if memory is not None:
        window.set_memory_count(len(memory))
        dialog = MemoryDialog(memory, window)

        def show_memory() -> None:
            dialog.refresh()
            dialog.show()
            dialog.raise_()
            dialog.activateWindow()

        window.memory_requested.connect(show_memory)
        bridge.memory.connect(window.set_memory_count)
        bridge.memory.connect(lambda _n: dialog.refresh() if dialog.isVisible() else None)
    window.mic_clicked.connect(assistant.toggle)
    window.online_toggled.connect(assistant.set_online)
    instance.show_requested.connect(window.bring_to_front)

    def quit_app() -> None:
        timers.shutdown()
        assistant.shutdown()
        if tray:
            tray.hide()
        if pet:
            pet.hide()
        app.quit()

    def set_wake(enabled: bool) -> None:
        settings.setValue("wake/enabled", enabled)
        assistant.set_wake(enabled)

    window.wake_toggled.connect(set_wake)

    def set_pet_visible(visible: bool) -> None:
        if pet is None:
            return
        settings.setValue("pet/visible", visible)
        pet.setVisible(visible)
        window.set_pet_visible(visible)
        if tray:
            tray.set_pet_visible(visible)

    window.quit_requested.connect(quit_app)
    if tray:
        bridge.status.connect(tray.set_status)
        bridge.session.connect(tray.set_session_active)
        bridge.wake.connect(tray.set_wake)
        tray.toggle_wake.connect(lambda: set_wake(not assistant.wake_enabled))
        tray.toggle_listening.connect(assistant.toggle)
        tray.quit_requested.connect(quit_app)
        tray.toggle_window.connect(
            lambda: window.hide() if window.isVisible() else window.bring_to_front())

    if pet:
        bridge.status.connect(pet.set_status)
        bridge.session.connect(pet.set_session_active)
        bridge.wake.connect(pet.set_wake)
        bridge.message.connect(pet.add_message)
        pet.clicked.connect(assistant.toggle)
        pet.listening_toggled.connect(assistant.toggle)
        pet.open_requested.connect(window.bring_to_front)
        pet.hide_requested.connect(lambda: set_pet_visible(False))
        pet.quit_requested.connect(quit_app)
        window.pet_toggled.connect(set_pet_visible)
        if tray:
            tray.toggle_pet.connect(lambda: set_pet_visible(not pet.isVisible()))

    # Ctrl+C in a terminal should still quit cleanly.
    signal.signal(signal.SIGINT, lambda *_: quit_app())
    pump = QTimer()
    pump.start(250)
    pump.timeout.connect(lambda: None)  # lets Python handle the signal

    window.set_session_active(False)
    start_in_standby = "--standby" in sys.argv[1:] and has_tray
    if not start_in_standby:         # --standby: stay in the tray until needed
        window.show()
    if pet:
        set_pet_visible(settings.value("pet/visible", True, type=bool))
        if choice.note:
            window.add_message("system", choice.note, False)
    assistant.preload()
    if config.SCREEN and settings.value("screen/enabled", False, type=bool):
        assistant.set_screen(True)   # the user's own earlier choice; off unless they turned it on
    if router is not None and not settings.value("actions/enabled", True, type=bool):
        assistant.set_actions(False)
    if start_in_standby or settings.value("wake/enabled", False, type=bool):
        assistant.set_wake(True)     # off by default: an open mic is the user's choice
    return app.exec()
