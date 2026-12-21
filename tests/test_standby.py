"""Standby: sensitivity, wake events, silence timeout, tray/window behaviour, autostart, env file."""
import dataclasses
import importlib
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

import config
import core.assistant as assistant_mod
from core.assistant import Assistant
from core.events import Message, SessionChanged, WakeChanged, WakeHeard
from gui import autostart
from gui.settings_dialog import (MAX_SENS, MIN_SENS, SettingsDialog,
                                 sensitivity_to_threshold, threshold_to_sensitivity)
from gui.standby import StandbyController
from tests.fakes import make_backends
from tests.test_wake import Detector


@pytest.fixture(autouse=True)
def fast_cooldown(monkeypatch):
    monkeypatch.setattr(assistant_mod, "WAKE_COOLDOWN", 0.05)


def until(cond, timeout=6.0):
    end = time.time() + timeout
    while time.time() < end and not cond():
        time.sleep(0.01)
    return cond()


def make(detector, thresholds=None, **kw):
    ev = []
    b = make_backends(wait_for_wake=detector, **kw)
    if thresholds is not None:
        b = dataclasses.replace(b, set_wake_threshold=thresholds.append)
    return Assistant(ev.append, loader=lambda: b), ev


# ---- sensitivity -----------------------------------------------------------------
def test_slider_maps_to_thresholds_and_back():
    assert sensitivity_to_threshold(5) == 0.5                       # the default
    assert sensitivity_to_threshold(MAX_SENS) == 0.2 and sensitivity_to_threshold(MIN_SENS) == 0.8
    assert sensitivity_to_threshold(99) == 0.2 and sensitivity_to_threshold(-4) == 0.8   # clamped
    for s in range(MIN_SENS, MAX_SENS + 1):
        assert threshold_to_sensitivity(sensitivity_to_threshold(s)) == s
    assert threshold_to_sensitivity(0.97) == MIN_SENS and threshold_to_sensitivity(0.0) == MAX_SENS


def test_threshold_chosen_before_the_models_load_is_applied_when_wake_starts():
    seen = []
    a, ev = make(Detector(hears=0), thresholds=seen)
    a.set_wake_threshold(0.7)                       # backends not loaded yet
    assert seen == []
    a.set_wake(True)
    assert until(lambda: seen == [0.7])


def test_threshold_changes_apply_live_and_are_clamped():
    seen = []
    a, ev = make(Detector(hears=0), thresholds=seen)
    a.set_wake(True)
    assert until(lambda: any(isinstance(e, WakeChanged) and e.enabled for e in ev))
    a.set_wake_threshold(0.3)
    a.set_wake_threshold(5.0)
    a.set_wake_threshold(-1)
    assert seen[-3:] == [0.3, 0.95, 0.05]
    a.set_wake(False)


def test_detector_threshold_setter_clamps():
    from wake import WakeDetector
    det = WakeDetector.__new__(WakeDetector)
    det.set_threshold(0.65); assert det.threshold == 0.65
    det.set_threshold(2); assert det.threshold == 0.95
    det.set_threshold(0); assert det.threshold == 0.05


# ---- wake flow --------------------------------------------------------------------------
def test_wake_emits_wakeheard_then_acknowledges_before_the_session_starts():
    order = []
    det = Detector(hears=1)
    a, ev = make(det, heard=["bye"], acknowledge=lambda: order.append("ack"))
    a.set_wake(True)
    assert until(lambda: any(isinstance(e, SessionChanged) and e.active for e in ev))
    kinds = [type(e).__name__ for e in ev]
    assert kinds.index("WakeHeard") < kinds.index("SessionChanged")
    assert order == ["ack"]
    a.set_wake(False)


def test_a_failing_acknowledge_never_stops_the_conversation():
    def boom():
        raise RuntimeError("no audio device")
    det = Detector(hears=1)
    a, ev = make(det, heard=["bye"], acknowledge=boom)
    a.set_wake(True)
    assert until(lambda: any(isinstance(e, Message) and e.text == "bye" for e in ev))
    assert not any(type(e).__name__ == "Failure" for e in ev)
    a.set_wake(False)


def test_the_detector_is_paused_for_the_whole_conversation_including_speech():
    """wait_for_wake (the only thing that listens for the phrase) is not
    running while Bati thinks or speaks, so it cannot hear itself."""
    state = {"in_wait": False, "overlap": False, "session": False}

    class Spy(Detector):
        def __call__(self, should_stop):
            state["in_wait"] = True
            if state["session"]:
                state["overlap"] = True
            try:
                return super().__call__(should_stop)
            finally:
                state["in_wait"] = False

    det = Spy(hears=1)
    ev = []
    b = make_backends(wait_for_wake=det, heard=["tell me a story", "bye"], play=0.2,
                      replies=("Once upon a time.", "The end."))
    a = Assistant(lambda e: (ev.append(e), state.update(
        session=e.active) if isinstance(e, SessionChanged) else None), loader=lambda: b)
    a.set_wake(True)
    assert until(lambda: any(isinstance(e, SessionChanged) and not e.active for e in ev), 10)
    assert not state["overlap"]
    a.set_wake(False)


def test_standby_returns_after_about_18_seconds_of_silence():
    assert assistant_mod.MAX_IDLE_LISTENS * assistant_mod.LISTEN_WINDOW == 18.0
    det = Detector(hears=1)
    a, ev = make(det, heard=[])                     # never says anything
    a.set_wake(True)
    assert until(lambda: any(isinstance(e, Message) and "no speech heard" in e.text for e in ev))
    assert until(lambda: det.calls >= 2)            # back to waiting for the wake word
    a.set_wake(False)


def test_silence_timeout_comes_from_the_setting(monkeypatch):
    monkeypatch.setenv("BATI_SILENCE_TIMEOUT", "30")
    importlib.reload(config)
    try:
        importlib.reload(assistant_mod)
        assert assistant_mod.MAX_IDLE_LISTENS == 5
        monkeypatch.setenv("BATI_SILENCE_TIMEOUT", "1")
        importlib.reload(config); importlib.reload(assistant_mod)
        assert assistant_mod.MAX_IDLE_LISTENS == 1  # never zero
    finally:
        monkeypatch.delenv("BATI_SILENCE_TIMEOUT")
        importlib.reload(config); importlib.reload(assistant_mod)


# ---- StandbyController -------------------------------------------------------------------------
class FakeWindow:
    def __init__(self, visible=False):
        self.visible, self.log = visible, []

    def isVisible(self): return self.visible
    def show_without_focus(self): self.visible = True; self.log.append("show")
    def hide(self): self.visible = False; self.log.append("hide")


@pytest.fixture
def settings(tmp_path):
    from PySide6.QtCore import QSettings
    return QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)


def test_window_pops_up_on_wake_and_returns_to_standby_afterwards(settings):
    w = FakeWindow()
    c = StandbyController(w, settings, has_tray=True)
    c.on_wake_changed(True, "hey jarvis")
    c.on_session(True); c.on_woke()
    assert w.visible
    c.on_session(False)
    assert not w.visible and w.log == ["show", "hide"]


def test_a_window_the_user_opened_is_never_hidden(settings):
    w = FakeWindow(visible=True)
    c = StandbyController(w, settings, has_tray=True)
    c.on_wake_changed(True, "x")
    c.on_woke(); c.on_session(False)
    assert w.visible and w.log == []


def test_taking_over_by_hand_keeps_the_window_open(settings):
    w = FakeWindow()
    c = StandbyController(w, settings, has_tray=True)
    c.on_wake_changed(True, "x")
    c.on_woke(); c.user_took_over(); c.on_session(False)
    assert w.visible


def test_without_a_tray_nothing_ever_hides(settings):
    w = FakeWindow()
    c = StandbyController(w, settings, has_tray=False)
    c.on_wake_changed(True, "x")
    c.on_woke(); c.on_session(False)
    assert w.log == []


def test_show_on_wake_can_be_switched_off_and_is_remembered(settings):
    w = FakeWindow()
    c = StandbyController(w, settings, has_tray=True)
    assert c.show_on_wake is True                              # default
    c.set_show_on_wake(False)
    assert StandbyController(w, settings, True).show_on_wake is False
    c.on_wake_changed(True, "x"); c.on_woke()
    assert w.log == []


def test_turning_wake_off_mid_conversation_leaves_the_window_up(settings):
    w = FakeWindow()
    c = StandbyController(w, settings, has_tray=True)
    c.on_wake_changed(True, "x"); c.on_woke()
    c.on_wake_changed(False, ""); c.on_session(False)
    assert w.visible                                           # no longer standby: don't vanish on the user


# ---- settings dialog ---------------------------------------------------------------------------------
def test_settings_dialog_reports_changes(settings):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    d = SettingsDialog(0.5, True, False, "hey jarvis")
    got = {"t": [], "s": [], "a": []}
    d.threshold_changed.connect(got["t"].append)
    d.show_on_wake_changed.connect(got["s"].append)
    d.autostart_changed.connect(got["a"].append)
    assert d._slider.value() == 5 and "HEY JARVIS" in d._phrase.text()
    d._slider.setValue(7)
    assert got["t"] == [0.3] and "0.30" in d._readout.text() and d.threshold == 0.3
    d._show.setChecked(False); d._login.setChecked(True)
    assert got["s"] == [False] and got["a"] == [True]
    d.set_phrase("")
    assert "NOT LOADED" in d._phrase.text()


# ---- autostart ---------------------------------------------------------------------------------------
def test_autostart_writes_a_valid_standby_entry_and_removes_it(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert not autostart.is_enabled()
    path = autostart.enable(tmp_path / "bati app")
    assert path == tmp_path / "autostart" / "bati.desktop" and autostart.is_enabled()
    text = path.read_text()
    assert "Type=Application" in text and "Name=Bati" in text
    assert "-m gui --standby" in text
    assert f"Path={tmp_path / 'bati app'}" in text
    autostart.enable(); autostart.enable()                     # idempotent
    assert len(list((tmp_path / "autostart").iterdir())) == 1
    autostart.disable(); autostart.disable()                   # and harmless when already gone
    assert not autostart.is_enabled()


def test_autostart_exec_line_quotes_paths_with_spaces(tmp_path):
    venv = tmp_path / "my app" / ".venv" / "bin"
    venv.mkdir(parents=True)
    (venv / "python").write_text("")
    exec_line = [l for l in autostart.content(tmp_path / "my app").splitlines() if l.startswith("Exec=")][0]
    assert exec_line == f"Exec='{venv / 'python'}' -m gui --standby"


# ---- ~/.config/bati/bati.env -----------------------------------------------------------------------------
def test_env_file_supplies_settings_but_real_environment_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    (tmp_path / "bati").mkdir()
    (tmp_path / "bati" / "bati.env").write_text(
        "# comment\nBATI_WAKE_THRESHOLD=0.8\nBATI_WAKE_REPLY = \"yes\"\nBATI_KEEP=from_file\n"
        "NOT_BATI=1\nbroken line\nBATI_EMPTY=\n")
    monkeypatch.setenv("BATI_KEEP", "from_env")
    for k in ("BATI_WAKE_THRESHOLD", "BATI_WAKE_REPLY", "NOT_BATI", "BATI_EMPTY"):
        monkeypatch.delenv(k, raising=False)
    config._load_env_file()
    assert os.environ["BATI_WAKE_THRESHOLD"] == "0.8"
    assert os.environ["BATI_WAKE_REPLY"] == "yes"              # quotes and spaces stripped
    assert os.environ["BATI_KEEP"] == "from_env"
    assert "NOT_BATI" not in os.environ                        # only BATI_* keys are read
    for k in ("BATI_WAKE_THRESHOLD", "BATI_WAKE_REPLY", "BATI_EMPTY"):
        os.environ.pop(k, None)


def test_missing_env_file_is_fine(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "nothing"))
    config._load_env_file()


# ---- window / tray ------------------------------------------------------------------------------------------
def test_window_shows_without_taking_focus_and_has_a_settings_button(tmp_path):
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtWidgets import QApplication
    from gui.animator import Animator
    from gui.window import MainWindow
    QApplication.instance() or QApplication([])
    w = MainWindow(True, Animator(), QSettings(str(tmp_path / "w.ini"), QSettings.Format.IniFormat))
    asked = []
    w.settings_requested.connect(lambda: asked.append(1))
    w._settings_btn.click()
    assert asked == [1]
    w.show_without_focus()
    assert w.isVisible()
    assert not w.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)    # flag restored
    w.hide()
