"""Pet: pose maths, bubble policy, platform choice, animator sharing, window."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QApplication

from core.events import Status
from gui import platform_select
from gui.animator import Animator
from gui.pet_bubble import BubbleText
from gui.pet_character import PetCharacter
from gui.pet_window import PetWindow


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def run(c: PetCharacter, status: Status, mic=0.0, out=0.0, seconds=2.0):
    c.set_status(status)
    for _ in range(int(seconds * 30)):
        c.advance(1 / 30, mic, out)


# ---- character -----------------------------------------------------------
def test_listening_perks_ears_and_opens_eyes():
    c = PetCharacter(seed=1)
    run(c, Status.LISTENING, mic=0.8)
    assert c.ear > 0.95 and c.wide > 0.95 and c.wing > 0.25


def test_speaking_opens_mouth_with_output_level_only():
    c = PetCharacter(seed=1)
    run(c, Status.SPEAKING, out=0.9)
    assert c.mouth > 0.7 and c.wing > 0.3
    quiet = PetCharacter(seed=1)
    run(quiet, Status.SPEAKING, out=0.0)
    assert quiet.mouth < 0.05


def test_mic_level_does_not_move_the_mouth_or_wings_while_speaking():
    c = PetCharacter(seed=1)
    run(c, Status.SPEAKING, mic=1.0, out=0.0)
    assert c.mouth < 0.05 and c.level < 0.05


def test_thinking_tilts_looks_around_and_shows_dots():
    c = PetCharacter(seed=1)
    c.set_status(Status.THINKING)
    tilts, looks, dots = [], [], set()
    for _ in range(150):
        c.advance(1 / 30, 0, 0)
        tilts.append(c.tilt); looks.append(c.look); dots.add(c._dots)
    assert max(tilts) > 4 and min(tilts) < -4
    assert max(looks) > 0.5 and min(looks) < -0.5
    assert dots == {0, 1, 2, 3}


def test_idle_is_calm_and_loading_sleeps():
    c = PetCharacter(seed=1)
    run(c, Status.IDLE)
    assert c.ear < 0.05 and c.wing < 0.05 and c.mouth < 0.05 and c._dots == 0
    run(c, Status.LOADING)
    assert c.asleep and c._blink < 0.1


def test_blinks_happen_while_awake():
    c = PetCharacter(seed=3)
    c.set_status(Status.IDLE)
    seen_shut = False
    for _ in range(30 * 20):
        c.advance(1 / 30, 0, 0)
        seen_shut |= c._blink < 0.2
    assert seen_shut


def test_pose_is_frame_rate_independent():
    a, b = PetCharacter(seed=1), PetCharacter(seed=1)
    run(a, Status.LISTENING, mic=0.5, seconds=1.0)
    b.set_status(Status.LISTENING)
    for _ in range(120):
        b.advance(1 / 120, 0.5, 0)
    assert abs(a.ear - b.ear) < 0.02 and abs(a.wing - b.wing) < 0.03


# ---- bubble policy ------------------------------------------------------
def test_short_reply_shows_and_sentences_accumulate():
    b = BubbleText()
    b.on_message("bati", "Hello there.", False)
    assert b.text == "Hello there."
    b.on_message("bati", "How can I help?", True)
    assert b.text == "Hello there. How can I help?"


def test_long_reply_never_gets_a_bubble_even_if_it_started_short():
    b = BubbleText(max_chars=40)
    b.on_message("bati", "Short start.", False)
    assert b.text
    b.on_message("bati", "Then it just keeps going for a very long time.", True)
    assert b.text is None
    b.on_message("bati", "and more", True)
    assert b.text is None
    b.on_message("bati", "Next reply is short.", False)   # a fresh reply recovers
    assert b.text == "Next reply is short."


def test_user_turn_hides_and_system_notes_are_ignored():
    b = BubbleText()
    b.on_message("bati", "Hi.", False)
    b.on_message("system", "ONLINE: web lookups enabled.", False)
    assert b.text == "Hi."
    b.on_message("user", "what time is it", False)
    assert b.text is None


def test_cut_off_reply_is_replaced_with_the_spoken_part():
    b = BubbleText()
    b.on_message("bati", "One two three four.", False)
    b.on_message("bati", "One two …", False, replace=True)
    assert b.text == "One two …"


# ---- platform choice -----------------------------------------------------
def wayland_env(**kw):
    return {"WAYLAND_DISPLAY": "wayland-0", "XDG_SESSION_TYPE": "wayland",
            "DISPLAY": ":0", **kw}


def test_user_override_always_wins():
    env = wayland_env(QT_QPA_PLATFORM="wayland")
    assert platform_select.apply(env).platform == "wayland"
    assert env["QT_QPA_PLATFORM"] == "wayland"


def test_switches_to_xcb_only_when_its_libraries_load(monkeypatch):
    monkeypatch.setattr(platform_select, "missing_xcb_packages", lambda: [])
    env = wayland_env()
    assert platform_select.apply(env).platform == "xcb" and env["QT_QPA_PLATFORM"] == "xcb"

    monkeypatch.setattr(platform_select, "missing_xcb_packages", lambda: ["libxcb-cursor0"])
    env = wayland_env()
    choice = platform_select.apply(env)
    assert choice.platform == "wayland" and "QT_QPA_PLATFORM" not in env
    assert "sudo apt install libxcb-cursor0" in choice.note


def test_x11_sessions_and_pet_off_are_left_alone(monkeypatch):
    assert platform_select.apply({"DISPLAY": ":0"}).platform == ""
    monkeypatch.setattr(platform_select.config, "PET", False)
    assert platform_select.apply(wayland_env()).platform == ""


# ---- animator sharing ----------------------------------------------------
def test_animator_runs_while_any_surface_is_visible(app):
    a = Animator()
    a.set_active(True, owner="window")
    a.set_active(True, owner="pet")
    a.set_active(False, owner="window")
    assert a._timer.isActive()            # the pet still needs frames
    a.set_active(False, owner="pet")
    assert not a._timer.isActive()


# ---- window --------------------------------------------------------------
@pytest.fixture
def pet(app, tmp_path):
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    animator = Animator()
    w = PetWindow(animator, settings)
    yield w, animator
    w.hide()


def test_window_flags_are_frameless_transparent_on_top(pet):
    w, _ = pet
    flags = w.windowFlags()
    assert flags & Qt.WindowType.FramelessWindowHint
    assert flags & Qt.WindowType.WindowStaysOnTopHint
    assert w.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)


def test_showing_and_hiding_drives_the_shared_animator(pet):
    w, animator = pet
    w.show()
    assert animator._timer.isActive()
    w.hide()
    assert not animator._timer.isActive()


def test_bubble_follows_reply_then_lingers_and_clears(pet):
    w, _ = pet
    w.show()
    w.set_status(Status.SPEAKING)
    w.add_message("bati", "It is noon.", False)
    assert w._bubble.text == "It is noon."
    w.set_status(Status.IDLE)
    assert w._hide_timer.isActive()        # will clear itself shortly
    w._hide_bubble()
    assert w._bubble.text is None
    w.add_message("bati", "x" * 500, False)
    assert w._bubble.text is None          # long reply: no bubble


def test_clicking_the_pet_emits_clicked_but_a_drag_does_not(pet, qtbot=None):
    from PySide6.QtCore import QEvent, QPoint, QPointF
    from PySide6.QtGui import QMouseEvent
    w, _ = pet
    w.show()
    seen = []
    w.clicked.connect(lambda: seen.append(1))

    def mouse(kind, pos, button=Qt.MouseButton.LeftButton,
              held=Qt.MouseButton.LeftButton):
        e = QMouseEvent(kind, QPointF(pos), QPointF(pos), button, held,
                        Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(w, e)

    p = QPoint(120, 180)
    mouse(QEvent.Type.MouseButtonPress, p)
    mouse(QEvent.Type.MouseButtonRelease, p)
    assert w._click_timer.isActive()
    w._click_timer.stop()
    w._click_timer.timeout.emit()
    assert seen == [1]

    mouse(QEvent.Type.MouseButtonPress, p)
    mouse(QEvent.Type.MouseMove, QPoint(160, 220), Qt.MouseButton.NoButton)
    mouse(QEvent.Type.MouseButtonRelease, QPoint(160, 220))
    assert not w._click_timer.isActive() and seen == [1]


def test_context_menu_signals_exist_for_the_wiring(pet):
    w, _ = pet
    for name in ("open_requested", "listening_toggled", "hide_requested", "quit_requested"):
        assert hasattr(w, name)
