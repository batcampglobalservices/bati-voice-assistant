"""The floating pet: a frameless, transparent, always-on-top, draggable window.

It only draws and reports clicks; what clicks *do* is decided in gui/app.py.
Always-on-top and remembered positions need X11/XWayland: GNOME's Wayland
session lets applications neither stay above other windows nor place
themselves. Dragging, transparency and everything else work on both.
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QRectF, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import (QAction, QGuiApplication, QMouseEvent,
                           QPainter, QRegion)
from PySide6.QtWidgets import QMenu, QWidget

import levels
from core.events import Role, Status
from gui.animator import Animator
from gui.pet_bubble import BubbleText, paint_bubble
from gui.pet_character import PetCharacter
from gui.theme import mono

WIDTH, HEIGHT = 240, 262
PET_RECT = QRect(40, 100, 160, 160)       # where the character is drawn
BUBBLE_MAX_W = 224.0
BUBBLE_HIDE_MS = 3500                      # linger after the reply ends
DRAG_PIXELS = 6
DOUBLE_CLICK_MS = 260
CALM_STEP = 0.2                            # calm poses redraw at 5 fps


class PetWindow(QWidget):
    clicked = Signal()               # single click on the pet
    open_requested = Signal()        # double click / menu: show the main window
    listening_toggled = Signal()
    hide_requested = Signal()
    quit_requested = Signal()
    visibility_changed = Signal(bool)

    def __init__(self, animator: Animator, settings: QSettings) -> None:
        super().__init__()
        self._animator = animator
        self._settings = settings
        self._character = PetCharacter()
        self._bubble = BubbleText()
        self._bubble_font = mono(11)
        self._bubble_rect = QRectF()
        self._session_active = False

        self.setWindowTitle("Bati pet")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.Tool
                            | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAutoFillBackground(False)
        self.setStyleSheet("background: transparent;")
        self.setFixedSize(WIDTH, HEIGHT)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip("Click to talk · drag to move · double-click to open · right-click for more")
        self._update_mask()

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._hide_bubble)
        self._click_timer = QTimer(self)          # separates click from double-click
        self._click_timer.setSingleShot(True)
        self._click_timer.setInterval(DOUBLE_CLICK_MS)
        self._click_timer.timeout.connect(self.clicked)
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(500)
        self._save_timer.timeout.connect(self._save_position)

        self._press_pos: QPoint | None = None
        self._dragging = False
        self._calm_dt = 0.0

        animator.tick.connect(self._on_tick)
        self._restore_position()

    # ---- driven by core events ------------------------------------------
    def set_status(self, status: Status) -> None:
        self._character.set_status(status)
        if status in (Status.THINKING, Status.SPEAKING):
            self._hide_timer.stop()
        elif self._bubble.text:
            self._hide_timer.start(BUBBLE_HIDE_MS)   # linger, then fade away
        self.update()

    def set_session_active(self, active: bool) -> None:
        self._session_active = active

    def set_wake(self, enabled: bool, phrase: str = "") -> None:
        self._character.alert = enabled     # ears up while waiting for the phrase

    def add_message(self, role: Role, text: str, append: bool,
                    replace: bool = False, seconds: float = 0.0) -> None:
        self._bubble.on_message(role, text, append, replace)
        self._hide_timer.stop()
        self._update_mask()
        self.update()

    def _hide_bubble(self) -> None:
        self._bubble.clear()
        self._update_mask()
        self.update()

    # ---- animation and painting -----------------------------------------
    def _on_tick(self, dt: float) -> None:
        if not self.isVisible():
            return
        if self._character.status in (Status.IDLE, Status.LOADING):
            # nothing fast happens while idle: redraw 5x a second, not 10-30x
            self._calm_dt += dt
            if self._calm_dt < CALM_STEP:
                return
            dt, self._calm_dt = self._calm_dt, 0.0
        self._character.advance(dt, levels.mic.get(), levels.output.get())
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        self._character.paint(p, QRectF(PET_RECT))
        text = self._bubble.text
        if text:
            self._bubble_rect = paint_bubble(
                p, text, self._bubble_font, anchor_x=WIDTH / 2,
                bottom_y=PET_RECT.top() + 6, max_width=BUBBLE_MAX_W, bounds_w=WIDTH)
        else:
            self._bubble_rect = QRectF()

    def _update_mask(self) -> None:
        """Only the pet (and bubble) take clicks; the rest of the window is
        click-through so it never blocks what is underneath."""
        region = QRegion(PET_RECT.adjusted(10, 0, -10, 0))
        if self._bubble.text:
            region = region.united(QRegion(QRect(2, 4, WIDTH - 4, PET_RECT.top() + 2)))
        self.setMask(region)

    # ---- visibility ------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._animator.set_active(True, owner="pet")
        self.visibility_changed.emit(True)

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._animator.set_active(False, owner="pet")
        self.visibility_changed.emit(False)

    # ---- mouse: click, double-click, drag --------------------------------
    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
            self._dragging = False
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._press_pos is None or self._dragging:
            return
        moved = event.globalPosition().toPoint() - self._press_pos
        if abs(moved.x()) + abs(moved.y()) >= DRAG_PIXELS:
            self._dragging = True
            self._click_timer.stop()
            handle = self.windowHandle()
            if handle is not None:
                handle.startSystemMove()   # the compositor drags the window

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        was_press = self._press_pos is not None
        dragged = self._dragging
        self._press_pos, self._dragging = None, False
        if event.button() == Qt.MouseButton.LeftButton and was_press and not dragged:
            self._click_timer.start()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._click_timer.stop()
            self.open_requested.emit()

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        menu = QMenu(self)
        open_ = QAction("Open Bati", menu)
        open_.triggered.connect(self.open_requested)
        listen = QAction("Stop listening" if self._session_active else "Start listening", menu)
        listen.triggered.connect(self.listening_toggled)
        hide = QAction("Hide pet", menu)
        hide.triggered.connect(self.hide_requested)
        quit_ = QAction("Quit Bati", menu)
        quit_.triggered.connect(self.quit_requested)
        for action in (open_, listen):
            menu.addAction(action)
        menu.addSeparator()
        menu.addAction(hide)
        menu.addAction(quit_)
        menu.exec(event.globalPos())

    # ---- position ---------------------------------------------------------
    @staticmethod
    def _can_place() -> bool:
        return QGuiApplication.platformName() != "wayland"   # clients cannot place windows there

    def moveEvent(self, event) -> None:  # noqa: N802
        super().moveEvent(event)
        if self._can_place() and self.isVisible():
            self._save_timer.start()

    def _save_position(self) -> None:
        self._settings.setValue("pet/pos", self.pos())

    def _restore_position(self) -> None:
        if not self._can_place():
            return
        saved = self._settings.value("pet/pos")
        if isinstance(saved, QPoint) and self._on_a_screen(saved):
            self.move(saved)
            return
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            self.move(area.right() - WIDTH - 24, area.bottom() - HEIGHT - 24)

    def _on_a_screen(self, pos: QPoint) -> bool:
        probe = QRect(pos, self.size())
        return any(s.availableGeometry().intersects(probe)
                   for s in QGuiApplication.screens())
