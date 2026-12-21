"""Wake word: assistant loop with a fake detector, and the real detector."""
import time

import numpy as np
import pytest

import core.assistant as assistant_mod
from core.assistant import Assistant
from core.events import Failure, Message, SessionChanged, WakeChanged
from tests.fakes import make_backends


@pytest.fixture(autouse=True)
def fast_cooldown(monkeypatch):
    monkeypatch.setattr(assistant_mod, "WAKE_COOLDOWN", 0.05)


def until(cond, timeout=6.0):
    end = time.time() + timeout
    while time.time() < end and not cond():
        time.sleep(0.01)
    return cond()


class Detector:
    """Fake wait_for_wake: 'hears' the phrase after `delay`, once per entry in
    `hears`; otherwise waits until told to let go. Records every call."""

    def __init__(self, hears=1, delay=0.05):
        self.hears, self.delay = hears, delay
        self.calls, self.released = 0, 0

    def __call__(self, should_stop):
        self.calls += 1
        t0 = time.time()
        while not should_stop():
            if self.hears > 0 and time.time() - t0 >= self.delay:
                self.hears -= 1
                return True
            time.sleep(0.005)
        self.released += 1
        return False


def make(detector, **kw):
    ev = []
    b = make_backends(wait_for_wake=detector, **kw)
    return Assistant(ev.append, loader=lambda: b), ev


def test_wake_word_starts_a_conversation_then_rearms():
    det = Detector(hears=1)
    order = []
    a, ev = make(det, heard=["hello", "goodbye"], acknowledge=lambda: order.append("beep"))
    a.set_wake(True)
    assert until(lambda: any(isinstance(e, SessionChanged) and not e.active for e in ev))
    assert until(lambda: det.calls >= 2)            # back to listening for the phrase
    wakes = [e for e in ev if isinstance(e, WakeChanged)]
    assert wakes[0] == WakeChanged(True) and WakeChanged(True, "hey test") in wakes
    texts = [e.text for e in ev if isinstance(e, Message)]
    assert any(t.startswith("WAKE:") and "hey test" in t for t in texts)
    assert "hello" in texts
    assert order == ["beep"]
    # the beep and the wake message come before the session starts
    kinds = [type(e).__name__ for e in ev]
    assert kinds.index("SessionChanged") > max(i for i, e in enumerate(ev)
                                              if isinstance(e, Message) and e.text.startswith("WAKE:"))
    a.set_wake(False)
    assert until(lambda: det.released >= 1)


def test_turning_wake_off_releases_the_mic_and_starts_nothing():
    det = Detector(hears=0)
    a, ev = make(det)
    a.set_wake(True)
    assert until(lambda: det.calls == 1)
    a.set_wake(False)
    assert until(lambda: det.released == 1)
    assert not a.active
    assert not any(isinstance(e, SessionChanged) for e in ev)
    assert WakeChanged(False) in ev


def test_pressing_the_mic_button_takes_the_mic_from_the_detector():
    det = Detector(hears=0)
    a, ev = make(det, heard=["hi", "bye"])
    a.set_wake(True)
    assert until(lambda: det.calls == 1)
    a.start()                                   # user clicked the mic
    assert until(lambda: det.released == 1)     # detector let go
    assert until(lambda: not a.active)
    assert not any(isinstance(e, Message) and e.text.startswith("WAKE:") for e in ev)
    a.set_wake(False)


def test_no_detector_available_says_so_and_turns_off():
    a, ev = make(None)
    a.set_wake(True)
    assert until(lambda: WakeChanged(False) in ev)
    assert any(isinstance(e, Message) and "not available" in e.text for e in ev)
    assert not a.wake_enabled


def test_detector_crash_is_reported_and_wake_turns_off():
    def boom(should_stop):
        raise RuntimeError("mic gone")
    a, ev = make(boom)
    a.set_wake(True)
    assert until(lambda: WakeChanged(False) in ev)
    assert any(isinstance(e, Failure) and "mic gone" in e.message for e in ev)


def test_wake_can_be_turned_on_again_after_a_failure():
    calls = []

    def flaky(should_stop):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("once")
        while not should_stop():
            time.sleep(0.005)
        return False
    a, ev = make(flaky)
    a.set_wake(True)
    assert until(lambda: not a.wake_enabled)
    a.set_wake(True)
    assert until(lambda: len(calls) == 2)
    a.set_wake(False)


# ---- the real detector ----------------------------------------------------
@pytest.fixture(scope="module")
def real():
    import wake
    from scipy.signal import resample_poly
    import tts
    det = wake.WakeDetector("hey_jarvis", 0.5)

    def clip(text):
        s, rate = tts.synthesize(text)
        x = resample_poly(s.astype(np.float32), 16000, rate)
        pad = np.zeros(12000, dtype=np.float32)
        return np.concatenate([pad, x, pad]).astype(np.int16)
    return wake, det, clip


def peak(wake, det, audio):
    det.reset()
    best = 0.0
    for i in range(0, len(audio) - wake.FRAME_SAMPLES + 1, wake.FRAME_SAMPLES):
        det.feed(audio[i:i + wake.FRAME_SAMPLES])
        best = max(best, det.last_score)
    return best


def test_real_detector_hears_the_phrase_and_ignores_other_speech(real):
    wake, det, clip = real
    for t in ("Hey Jarvis", "hey jarvis what time is it"):
        assert peak(wake, det, clip(t)) > 0.9, t
    for t in ("What is the weather like in Paris today",
              "Tell me a long story about space", "Hey there, how are you"):
        assert peak(wake, det, clip(t)) < 0.1, t
    assert peak(wake, det, np.zeros(16000 * 10, dtype=np.int16)) < 0.01


def test_reset_forgets_the_phrase_so_it_cannot_retrigger(real):
    """Regression: openWakeWord's Model.reset() keeps the audio features, so
    re-arming right after a wake used to hear the old phrase again."""
    wake, det, clip = real
    audio = clip("Hey Jarvis")
    det.reset()
    for i in range(0, len(audio) - wake.FRAME_SAMPLES + 1, wake.FRAME_SAMPLES):
        det.feed(audio[i:i + wake.FRAME_SAMPLES])
    det.reset()
    silence = np.zeros(wake.FRAME_SAMPLES, dtype=np.int16)
    scores = []
    for _ in range(30):
        det.feed(silence)
        scores.append(det.last_score)
    assert max(scores) < 0.01


def test_wait_returns_on_the_phrase_and_releases_the_mic(real, monkeypatch):
    wake, det, clip = real
    audio = clip("Hey Jarvis")
    state = {"open": 0, "closed": 0}

    class FakeMic:
        def __init__(self):
            self.pos = 0

        def __enter__(self):
            state["open"] += 1
            return self

        def __exit__(self, *a):
            state["closed"] += 1

        def read(self, timeout=0.5):
            chunk = audio[self.pos:self.pos + 480]
            self.pos += 480
            return chunk if len(chunk) else None

    monkeypatch.setattr(wake, "MicStream", FakeMic)
    assert det.wait(lambda: False) is True
    assert state == {"open": 1, "closed": 1}


def test_wait_stops_when_asked_without_hearing_anything(real, monkeypatch):
    wake, det, _ = real
    calls = iter(range(10_000))

    class Quiet:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self, timeout=0.5): return np.zeros(480, dtype=np.int16)

    monkeypatch.setattr(wake, "MicStream", Quiet)
    assert det.wait(lambda: next(calls) > 200) is False


def test_model_names_and_errors():
    import wake
    assert {"hey_jarvis", "alexa", "hey_mycroft", "hey_marvin"} <= set(wake.bundled_models())
    assert "timer" in wake.bundled_models()          # present, just not a wake phrase
    path, phrase = wake.resolve_model("hey_jarvis")
    assert path.is_file() and phrase == "hey jarvis"
    with pytest.raises(ValueError, match="Unknown wake word"):
        wake.resolve_model("computer")
    with pytest.raises(ValueError, match="not found"):
        wake.resolve_model("x", "/nope/model.onnx")


def test_near_misses_are_logged_with_a_number_only_and_not_spammed(caplog):
    import logging
    from types import SimpleNamespace
    import wake
    det = SimpleNamespace(threshold=0.5, _last_note=-10.0)
    note = lambda score, now: wake.WakeDetector.note_score(det, score, now)
    with caplog.at_level(logging.INFO, logger="bati.wake"):
        note(0.05, 0.0)                      # silence: nothing
        note(0.31, 1.0)                      # close: logged
        note(0.40, 1.5)                      # within a second: not logged again
        note(0.45, 3.0)                      # later: logged
        note(0.80, 4.0)                      # a real wake is not a near miss
    lines = [r.getMessage() for r in caplog.records]
    assert lines == ["WAKE near miss: score 0.31, needs 0.50", "WAKE near miss: score 0.45, needs 0.50"]


def test_microphone_counts_frames_it_had_to_drop():
    import numpy as np
    from audio_in import MicStream
    mic = MicStream()
    block = np.zeros((480, 1), dtype=np.int16)
    for _ in range(300):
        mic._on_audio(block, 480, None, None)
    assert mic.dropped == 0 and mic.backlog == 300
    mic._on_audio(block, 480, None, None)
    assert mic.dropped == 1 and mic.backlog == 300
