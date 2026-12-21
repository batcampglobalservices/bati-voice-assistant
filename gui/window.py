"""Main window: boot screen, then equalizer, status, transcript, mic button."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QSettings, Qt, Signal
from PySide6.QtGui import QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton,
                               QStackedLayout, QVBoxLayout, QWidget)

from core.events import Role, Status
from gui.animator import Animator
from gui.boot import BootScreen
from gui.equalizer import Equalizer
from gui.icons import app_icon
from gui.logo import LogoWidget
from gui.mic_button import MicButton
from gui.scanlines import ScanlineOverlay
from gui.status_label import StatusLabel
from gui.terminal import TerminalView
from gui.theme import mono

_RULE = "background: #4a4a4a;"
_SCAN_BTN = ("QPushButton { border: 1px solid #4a4a4a; border-radius: 0; "
             "padding: 3px 4px; color: #8a8a8a; background: #000; } "
             "QPushButton:hover { color: #fff; border-color: #fff; }")


def _rule() -> QFrame:
    line = QFrame()
    line.setFixedHeight(1)
    line.setStyleSheet(_RULE)
    return line


def _caption(text: str) -> QLabel:
    label = QLabel(text)
    label.setFont(mono(10, spacing=3))
    label.setStyleSheet("color: #8a8a8a;")
    return label


class MainWindow(QWidget):
    mic_clicked = Signal()
    quit_requested = Signal()
    online_toggled = Signal(bool)
    pet_toggled = Signal(bool)
    wake_toggled = Signal(bool)
    memory_requested = Signal()
    actions_toggled = Signal(bool)
    screen_toggled = Signal(bool)
    settings_requested = Signal()

    def __init__(self, hide_on_close: bool, animator: Animator,
                 settings: QSettings, has_pet: bool = False,
                 has_memory: bool = False, has_actions: bool = False,
                 has_screen: bool = False) -> None:
        super().__init__()
        self._hide_on_close = hide_on_close
        self._animator = animator
        self._settings = settings
        self._booted = False
        self.setWindowTitle("BATI")
        self.setWindowIcon(app_icon())
        self.resize(440, 760)
        self.setMinimumSize(380, 600)

        self._eq = Equalizer(animator)
        self._status = StatusLabel(animator)
        self._detail = _caption("")
        self._detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._terminal = TerminalView(animator)
        self._mic = MicButton()
        self._mic.clicked.connect(self.mic_clicked)

        self._scan_btn = QPushButton()
        self._scan_btn.setFont(mono(10, spacing=2))
        self._scan_btn.setStyleSheet(_SCAN_BTN)
        self._scan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._scan_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._scan_btn.setToolTip("Toggle scanlines")
        self._scan_btn.clicked.connect(self._toggle_scanlines)

        self._mem_btn = QPushButton("MEMORY: 0")
        self._mem_btn.setFont(mono(10, spacing=2))
        self._mem_btn.setStyleSheet(_SCAN_BTN)
        self._mem_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._mem_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._mem_btn.setToolTip("See, or delete, what Bati remembers. "
                                 "Say “remember that …” to add something.")
        self._mem_btn.clicked.connect(self.memory_requested)
        self._mem_btn.setVisible(has_memory)

        self._settings_btn = QPushButton("SETTINGS")
        self._settings_btn.setFont(mono(10, spacing=2))
        self._settings_btn.setStyleSheet(_SCAN_BTN)
        self._settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._settings_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._settings_btn.setToolTip("Wake word sensitivity, standby, start at login")
        self._settings_btn.clicked.connect(self.settings_requested)

        self._actions_on = True
        self._act_btn = QPushButton()
        self._act_btn.setFont(mono(10, spacing=2))
        self._act_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._act_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._act_btn.setToolTip("Voice actions: volume, battery/CPU/disk status, open apps, "
                                 "lock screen, timers. Locking asks you to say yes first.")
        self._act_btn.clicked.connect(lambda: self.actions_toggled.emit(not self._actions_on))
        self._act_btn.setVisible(has_actions)
        self.set_actions(True)

        self._screen_on = False
        self._scr_btn = QPushButton()
        self._scr_btn.setFont(mono(10, spacing=2))
        self._scr_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._scr_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._scr_btn.setToolTip("Screen reading: when ON, asking \"what's on my screen?\" takes one "
                                 "screenshot, reads its text (secrets hidden), and deletes the image. "
                                 "Never automatic, and only you can switch it on.")
        self._scr_btn.clicked.connect(lambda: self.screen_toggled.emit(not self._screen_on))
        self._scr_btn.setVisible(has_screen)
        self.set_screen(False)

        self._wake_on = False
        self._wake_phrase = ""
        self._session = False
        self._wake_btn = QPushButton()
        self._wake_btn.setFont(mono(10, spacing=2))
        self._wake_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._wake_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._wake_btn.setToolTip("Start a conversation by saying the wake word. "
                                  "The microphone stays open while this is on "
                                  "(nothing is recorded or sent anywhere).")
        self._wake_btn.clicked.connect(lambda: self.wake_toggled.emit(not self._wake_on))

        self._pet_on = False
        self._pet_btn = QPushButton()
        self._pet_btn.setFont(mono(10, spacing=2))
        self._pet_btn.setStyleSheet(_SCAN_BTN)
        self._pet_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pet_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._pet_btn.setToolTip("Show or hide the floating desktop pet")
        self._pet_btn.clicked.connect(lambda: self.pet_toggled.emit(not self._pet_on))
        self._pet_btn.setVisible(has_pet)
        self.set_pet_visible(False)

        self._online = False   # every launch starts offline
        self._net_btn = QPushButton()
        self._net_btn.setFont(mono(10, spacing=2))
        self._net_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._net_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._net_btn.setToolTip("Allow web lookups (search, weather). Off by default.")
        self._net_btn.clicked.connect(self._toggle_online)
        self._style_net_button()

        title = QLabel("BATI")
        title.setFont(mono(13, bold=True, spacing=6))
        header = QHBoxLayout()
        header.setSpacing(10)
        header.addWidget(LogoWidget(18))
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self._settings_btn)
        controls = QHBoxLayout()
        controls.setSpacing(6)
        for button in (self._wake_btn, self._net_btn, self._scan_btn, self._pet_btn):
            controls.addWidget(button, 1)
        self._style_wake_button()

        frame = QFrame()
        frame.setObjectName("transcriptFrame")
        frame.setStyleSheet(
            "QFrame#transcriptFrame { border: 1px solid #4a4a4a; }")
        inner = QVBoxLayout(frame)
        inner.setContentsMargins(1, 1, 1, 1)
        inner.setSpacing(0)
        inner.addWidget(self._terminal)

        mic_row = QHBoxLayout()
        mic_row.addStretch(1)
        mic_row.addWidget(self._mic)
        mic_row.addStretch(1)

        page = QWidget()
        col = QVBoxLayout(page)
        col.setContentsMargins(20, 16, 20, 18)
        col.setSpacing(0)
        col.addLayout(header)
        col.addSpacing(10)
        col.addLayout(controls)
        col.addSpacing(10)
        col.addWidget(_rule())
        col.addSpacing(14)
        col.addWidget(self._eq)
        col.addWidget(self._status)
        col.addWidget(self._detail)
        col.addSpacing(14)
        col.addWidget(_caption("// TRANSCRIPT"))
        tools_row = QHBoxLayout()
        tools_row.setSpacing(6)
        for button in (self._scr_btn, self._act_btn, self._mem_btn):
            tools_row.addWidget(button, 1)
        col.addLayout(tools_row)
        col.addSpacing(4)
        col.addWidget(frame, 1)
        col.addSpacing(16)
        col.addLayout(mic_row)

        self._boot = BootScreen(animator)
        self._boot.finished.connect(self._after_boot)
        self._stack = QStackedLayout(self)
        self._stack.setContentsMargins(0, 0, 0, 0)
        self._stack.addWidget(self._boot)
        self._stack.addWidget(page)

        self._scan = ScanlineOverlay(self)
        self._apply_scanlines(settings.value("scanlines", True, type=bool))

        space = QShortcut(QKeySequence(Qt.Key.Key_Space), self)
        space.activated.connect(self._on_space)

        self.set_status(Status.LOADING)
        self.set_session_active(False)

    # ---- slots driven by core events -----------------------------------
    def set_status(self, status: Status) -> None:
        self._eq.set_status(status)
        self._status.set_status(status)
        self._terminal.set_status(status)
        self._animator.set_fast(status in (
            Status.LISTENING, Status.THINKING, Status.SPEAKING))

    def set_session_active(self, active: bool) -> None:
        self._session = active
        self._mic.set_active(active)
        self._refresh_detail()

    def set_wake(self, enabled: bool, phrase: str = "") -> None:
        self._wake_on = enabled
        self._wake_phrase = phrase
        self._style_wake_button()
        self._refresh_detail()

    def _refresh_detail(self) -> None:
        if self._session:
            text = "SAY “GOODBYE” TO END"
        elif self._wake_on:
            text = (f"SAY “{self._wake_phrase.upper()}”" if self._wake_phrase
                    else "WAKE WORD LOADING")
        else:
            text = "[ SPACE ] TO TALK"
        self._detail.setText(text)

    def _style_wake_button(self) -> None:
        on = self._wake_on
        self._wake_btn.setText("WAKE: ON" if on else "WAKE: OFF")
        self._wake_btn.setStyleSheet(
            "QPushButton { border: 1px solid #fff; border-radius: 0; padding: 3px 4px; "
            + ("background: #fff; color: #000; }" if on else
               "border-color: #4a4a4a; background: #000; color: #8a8a8a; } "
               "QPushButton:hover { color: #fff; border-color: #fff; }"))

    def add_message(self, role: Role, text: str, append: bool,
                    replace: bool = False, seconds: float = 0.0) -> None:
        self._terminal.add(role, text, append, replace, seconds)

    def show_error(self, text: str) -> None:
        self._terminal.add("system", f"ERROR: {text}")

    def set_actions(self, enabled: bool) -> None:
        self._actions_on = enabled
        self._act_btn.setText("ACTIONS: ON" if enabled else "ACTIONS: OFF")
        self._act_btn.setStyleSheet(
            "QPushButton { border: 1px solid #fff; border-radius: 0; padding: 3px 4px; "
            + ("background: #fff; color: #000; }" if enabled else
               "border-color: #4a4a4a; background: #000; color: #8a8a8a; } "
               "QPushButton:hover { color: #fff; border-color: #fff; }"))

    def set_screen(self, enabled: bool) -> None:
        self._screen_on = enabled
        self._scr_btn.setText("SCREEN: ON" if enabled else "SCREEN: OFF")
        self._scr_btn.setStyleSheet(
            "QPushButton { border: 1px solid #fff; border-radius: 0; padding: 3px 4px; "
            + ("background: #fff; color: #000; }" if enabled else
               "border-color: #4a4a4a; background: #000; color: #8a8a8a; } "
               "QPushButton:hover { color: #fff; border-color: #fff; }"))

    def set_memory_count(self, count: int) -> None:
        self._mem_btn.setText(f"MEMORY: {count}")

    def set_pet_visible(self, on: bool) -> None:
        self._pet_on = on
        self._pet_btn.setText("PET: ON" if on else "PET: OFF")

    # ---- boot / scanlines ----------------------------------------------
    def _after_boot(self) -> None:
        self._stack.setCurrentIndex(1)
        self._eq.flash()
        self._scan.raise_()

    def _on_space(self) -> None:
        if self._stack.currentIndex() == 0:
            self._boot.skip()
        else:
            self.mic_clicked.emit()

    def _toggle_online(self) -> None:
        self._online = not self._online
        self._style_net_button()
        self.online_toggled.emit(self._online)

    def _style_net_button(self) -> None:
        on = self._online
        self._net_btn.setText("ONLINE" if on else "OFFLINE")
        self._net_btn.setStyleSheet(
            "QPushButton { border: 1px solid #fff; border-radius: 0; padding: 3px 4px; "
            + ("background: #fff; color: #000; }" if on else
               "background: #000; color: #fff; } QPushButton:hover { background: #1c1c1c; }"))

    def _toggle_scanlines(self) -> None:
        on = not self._scan.isVisible()
        self._settings.setValue("scanlines", on)
        self._apply_scanlines(on)

    def _apply_scanlines(self, on: bool) -> None:
        self._scan.setVisible(on)
        self._scan_btn.setText("SCAN: ON" if on else "SCAN: OFF")

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._scan.setGeometry(self.rect())
        self._scan.raise_()

    # ---- window behaviour ----------------------------------------------
    def bring_to_front(self) -> None:
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.raise_()
        self.activateWindow()

    def show_without_focus(self) -> None:
        """Appear (e.g. on the wake word) without stealing keyboard focus."""
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.show()
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)

    def _sync_animation(self) -> None:
        self._animator.set_active(self.isVisible() and not self.isMinimized())

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._booted:
            self._booted = True
            self._boot.start()
            self._boot.setFocus()
        self._sync_animation()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._sync_animation()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self._sync_animation()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self._hide_on_close:
            event.ignore()
            self.hide()  # keep running in the tray
        else:
            event.accept()
            self.quit_requested.emit()
