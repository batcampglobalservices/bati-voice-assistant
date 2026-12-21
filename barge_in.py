"""Listens while Bati talks and detects the user interrupting.

Needs echo cancellation (or headphones), otherwise Bati hears itself.
One mic stream is used for both detecting and then recording the
interruption, so none of the user's first words are lost.
"""
from __future__ import annotations

import collections
import threading
import time

import numpy as np
import webrtcvad

from audio_in import FRAME_MS, SAMPLE_RATE, MicStream
from vad import Endpointer

TRIGGER_MS = 350          # sustained speech needed to count as an interruption
TRIGGER_RATIO = 0.8       # share of those frames that must be speech
VAD_AGGRESSIVENESS = 3    # strictest: ignores residual echo and room noise
MAX_UTTERANCE_S = 15.0


class BargeInMonitor:
    def __init__(self, trigger_ms: int = TRIGGER_MS) -> None:
        self._trigger_frames = trigger_ms // FRAME_MS
        self._triggered = threading.Event()
        self._done = threading.Event()
        self._closed = threading.Event()
        self._audio = np.zeros(0, dtype=np.float32)
        self._error: BaseException | None = None
        self._thread = threading.Thread(target=self._run, name="bati-barge",
                                        daemon=True)

    def start(self) -> "BargeInMonitor":
        self._thread.start()
        return self

    def triggered(self) -> bool:
        return self._triggered.is_set()

    def finish(self, should_stop=lambda: False) -> np.ndarray:
        """After a trigger: wait until the user stops talking; return it."""
        while not self._done.wait(0.05):
            if should_stop():
                break
        return self._audio

    def close(self) -> None:
        self._closed.set()
        self._thread.join(timeout=2)

    # ---- worker ---------------------------------------------------------
    def _run(self) -> None:
        try:
            self._watch()
        except BaseException as exc:  # noqa: BLE001 - never kill playback
            self._error = exc
        finally:
            self._done.set()

    def _watch(self) -> None:
        vad = webrtcvad.Vad(VAD_AGGRESSIVENESS)
        recent: collections.deque[bool] = collections.deque(
            maxlen=self._trigger_frames)
        pre: collections.deque[np.ndarray] = collections.deque(
            maxlen=self._trigger_frames + 10)
        endpointer: Endpointer | None = None
        started = time.monotonic()

        with MicStream() as mic:
            while not self._closed.is_set():
                frame = mic.read(0.1)
                if frame is None:
                    continue
                if endpointer is None:
                    pre.append(frame)
                    recent.append(vad.is_speech(frame.tobytes(), SAMPLE_RATE))
                    if (len(recent) == recent.maxlen
                            and sum(recent) >= TRIGGER_RATIO * recent.maxlen):
                        endpointer = Endpointer(silence_ms=800)
                        endpointer.seed(pre)
                        started = time.monotonic()
                        self._triggered.set()
                    continue
                endpointer.feed(frame)
                if endpointer.done or time.monotonic() - started > MAX_UTTERANCE_S:
                    self._audio = endpointer.audio()
                    return
            if endpointer is not None:  # closed mid-utterance
                self._audio = endpointer.audio()
