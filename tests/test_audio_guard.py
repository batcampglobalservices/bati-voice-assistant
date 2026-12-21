"""Regression: Bati aborted (libpulse assertion) when two threads opened or
closed PortAudio streams at the same instant, e.g. barge-in opening the mic
while the speaker opened for the next sentence. Every stream lifecycle call
must now run under audio_guard.LOCK, one at a time."""
import threading
import time

import numpy as np
import pytest

import audio_guard
import audio_in
import chime
import echo_cancel
import tts


class Probe:
    """Fake sounddevice streams that record whether the lock was held and
    whether two lifecycle calls ever overlapped."""

    def __init__(self):
        self.unlocked, self.overlaps, self.calls = [], 0, []
        self._busy = 0
        self._mutex = threading.Lock()

    def lifecycle(self, name):
        if not audio_guard.LOCK._is_owned():
            self.unlocked.append(name)
        with self._mutex:
            self._busy += 1
            if self._busy > 1:
                self.overlaps += 1
        time.sleep(0.005)                          # widen the race window
        with self._mutex:
            self._busy -= 1
        self.calls.append(name)

    def stream_class(self, kind):
        probe = self

        class Stream:
            latency = 0.0

            def __init__(self, *a, **kw):
                probe.lifecycle(f"{kind}.open")

            def start(self): probe.lifecycle(f"{kind}.start")
            def stop(self): probe.lifecycle(f"{kind}.stop")
            def abort(self): probe.lifecycle(f"{kind}.abort")
            def close(self): probe.lifecycle(f"{kind}.close")
            def write(self, data): pass            # reads/writes are NOT lifecycle calls

        return Stream


@pytest.fixture
def probe(monkeypatch):
    p = Probe()
    for mod in (audio_in, tts, chime):
        monkeypatch.setattr(mod.sd, "InputStream", p.stream_class("in"), raising=False)
        monkeypatch.setattr(mod.sd, "OutputStream", p.stream_class("out"), raising=False)
    return p


def test_mic_open_and_close_hold_the_lock(probe):
    with audio_in.MicStream():
        pass
    assert probe.calls == ["in.open", "in.start", "in.stop", "in.close"]
    assert probe.unlocked == []


def test_speaker_open_close_and_abort_hold_the_lock(probe):
    sp = tts.Speaker()
    sp.play(np.zeros(2205, dtype=np.int16), 22050)
    sp.close()
    sp.play(np.zeros(2205, dtype=np.int16), 22050)
    sp.close(abort=True)
    assert probe.calls.count("out.open") == 2 and "out.abort" in probe.calls
    assert probe.unlocked == []


def test_chime_holds_the_lock_and_still_closes_on_error(probe, monkeypatch):
    chime.play()
    assert probe.calls == ["out.open", "out.start", "out.stop", "out.close"]
    assert probe.unlocked == []

    class Boom(probe.stream_class("out")):
        def write(self, data):
            raise RuntimeError("device vanished")
    monkeypatch.setattr(chime.sd, "OutputStream", Boom)
    probe.calls.clear()
    with pytest.raises(RuntimeError):
        chime.play()
    assert probe.calls[-2:] == ["out.stop", "out.close"] and probe.unlocked == []


def test_device_rescan_holds_the_lock(monkeypatch):
    seen = []
    monkeypatch.setattr(echo_cancel.sd, "_terminate", lambda: seen.append(audio_guard.LOCK._is_owned()))
    monkeypatch.setattr(echo_cancel.sd, "_initialize", lambda: seen.append(audio_guard.LOCK._is_owned()))
    monkeypatch.setattr(echo_cancel.sd, "query_devices", lambda: (seen.append(audio_guard.LOCK._is_owned()) or [
        {"name": echo_cancel.SOURCE_NAME, "max_input_channels": 1, "max_output_channels": 0},
        {"name": echo_cancel.SINK_NAME, "max_input_channels": 0, "max_output_channels": 1}]))
    assert echo_cancel._find_devices() == (0, 1)
    assert seen == [True, True, True]


def test_barge_in_mic_and_speaker_opening_together_never_overlap(probe):
    """The exact race from the crash logs, many times over."""
    errors = []

    def speaker():
        try:
            for _ in range(15):
                s = tts.Speaker()
                s.play(np.zeros(2205, dtype=np.int16), 22050)
                s.close()
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    def mic():
        try:
            for _ in range(15):
                with audio_in.MicStream():
                    pass
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=f) for f in (speaker, mic, mic, speaker)]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    assert not errors
    assert probe.overlaps == 0 and probe.unlocked == []
    assert len(probe.calls) == 15 * 4 * 4
