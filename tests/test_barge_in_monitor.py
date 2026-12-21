"""BargeInMonitor with scripted mic input: real VAD, real Piper speech."""
import threading
import time

import numpy as np
import pytest

import barge_in
from audio_in import FRAME_SAMPLES

tts = pytest.importorskip("tts")
RNG = np.random.default_rng(0)


def speech16k(text: str) -> np.ndarray:
    samples, rate = tts.synthesize(text)
    n = int(len(samples) * 16000 / rate)
    return np.interp(np.linspace(0, len(samples) - 1, n),
                     np.arange(len(samples)), samples).astype(np.int16)


def noise(seconds: float) -> np.ndarray:
    return (RNG.normal(0, 20, int(seconds * 16000))).astype(np.int16)


class ScriptedMic:
    def __init__(self, signal: np.ndarray) -> None:
        n = len(signal) // FRAME_SAMPLES
        self.frames = [signal[i * FRAME_SAMPLES:(i + 1) * FRAME_SAMPLES]
                       for i in range(n)]
        self.i = 0

    def __enter__(self): return self
    def __exit__(self, *a): pass

    def read(self, timeout=0.5):
        if self.i < len(self.frames):
            self.i += 1
            return self.frames[self.i - 1]
        time.sleep(0.005)
        return None


class _RecordingEvent(threading.Event):
    """Notes which mic frame we were on when the trigger fired."""
    def __init__(self, mic):
        super().__init__()
        self.mic, self.frame = mic, None

    def set(self):
        self.frame = self.mic.i
        super().set()


def run_monitor(monkeypatch, signal):
    mic = ScriptedMic(signal)
    monkeypatch.setattr(barge_in, "MicStream", lambda: mic)
    m = barge_in.BargeInMonitor()
    m._triggered = _RecordingEvent(mic)
    return m.start(), mic


def wait(cond, timeout=5):
    end = time.time() + timeout
    while not cond() and time.time() < end:
        time.sleep(0.01)
    return cond()


def test_triggers_on_sustained_speech_and_captures_whole_utterance(monkeypatch):
    voice = speech16k("Hold on, I have a different question about the weather.")
    lead = noise(3.0)
    m, mic = run_monitor(monkeypatch, np.concatenate([lead, voice, noise(2.0)]))
    assert wait(m.triggered)
    onset_frame = len(lead) // FRAME_SAMPLES
    reaction_ms = (m._triggered.frame - onset_frame) * 30
    assert 250 <= reaction_ms <= 700, reaction_ms          # ~350 ms rule
    audio = m.finish()
    m.close()
    # the captured utterance includes the first words (pre-roll), not just
    # what came after the trigger: at least the whole spoken duration
    assert len(audio) / 16000 >= len(voice) / 16000 * 0.9


def test_ignores_noise_only(monkeypatch):
    m, _ = run_monitor(monkeypatch, noise(4.0))
    time.sleep(0.6)
    assert not m.triggered()
    m.close()


def test_ignores_short_blip(monkeypatch):
    blip = speech16k("Hmm.")[: int(0.12 * 16000)]           # ~120 ms (VAD hangover adds a little)
    m, _ = run_monitor(monkeypatch, np.concatenate([noise(1), blip, noise(2)]))
    time.sleep(0.6)
    assert not m.triggered()
    m.close()
