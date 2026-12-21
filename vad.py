"""Voice-activity helpers shared by the recorder and the barge-in monitor."""
from __future__ import annotations

import collections
from collections.abc import Iterable

import numpy as np
import webrtcvad

from audio_in import FRAME_MS, SAMPLE_RATE


class Endpointer:
    """Feed 30 ms frames; it finds where one utterance starts and ends."""

    def __init__(self, silence_ms: int = 800, aggressiveness: int = 2,
                 pre_roll_frames: int = 10) -> None:
        self._vad = webrtcvad.Vad(aggressiveness)
        self._pre: collections.deque[np.ndarray] = collections.deque(
            maxlen=pre_roll_frames)
        self._frames: list[np.ndarray] = []
        self._silent = 0
        self._limit = silence_ms // FRAME_MS
        self.started = False
        self.done = False

    def seed(self, frames: Iterable[np.ndarray]) -> None:
        """Begin already 'in speech', e.g. with audio captured before we knew."""
        self._frames = list(frames)
        self.started = True

    def feed(self, frame: np.ndarray) -> None:
        speech = self._vad.is_speech(frame.tobytes(), SAMPLE_RATE)
        if not self.started:
            self._pre.append(frame)
            if speech:
                self.started = True
                self._frames.extend(self._pre)
            return
        self._frames.append(frame)
        self._silent = 0 if speech else self._silent + 1
        if self._silent >= self._limit:
            self.done = True

    def audio(self) -> np.ndarray:
        if not self._frames:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(self._frames).astype(np.float32) / 32768.0
