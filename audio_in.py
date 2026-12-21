"""Microphone as a stream of 30 ms int16 frames (callback + queue)."""
from __future__ import annotations

import queue

import numpy as np
import sounddevice as sd

import audio_guard
import levels
from audio_route import route

SAMPLE_RATE = 16000
FRAME_MS = 30
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000  # 480


class MicStream:
    """Context manager. read() returns the next frame, or None on timeout."""

    def __init__(self) -> None:
        self._q: queue.Queue[np.ndarray] = queue.Queue(maxsize=300)
        self._stream: sd.InputStream | None = None
        self.dropped = 0                   # frames lost because the reader fell behind

    @property
    def backlog(self) -> int:
        """Frames waiting to be read (each 30 ms). Large = the reader is starved of CPU."""
        return self._q.qsize()

    def __enter__(self) -> "MicStream":
        with audio_guard.LOCK:                 # never open while another thread opens/closes
            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                blocksize=FRAME_SAMPLES, device=route.input_device,
                callback=self._on_audio,
            )
            self._stream.start()
        return self

    def __exit__(self, *exc: object) -> None:
        if self._stream:
            with audio_guard.LOCK:
                try:
                    self._stream.stop()
                finally:
                    self._stream.close()
                    self._stream = None
        levels.mic.set(0.0)

    def _on_audio(self, indata: np.ndarray, frames: int, time, status) -> None:
        levels.mic.set(levels.level_of(indata[:, 0]))
        try:
            self._q.put_nowait(indata[:, 0].copy())
        except queue.Full:
            self.dropped += 1  # reader fell behind; drop rather than block the audio thread

    def read(self, timeout: float = 0.5) -> np.ndarray | None:
        try:
            return self._q.get(timeout=timeout)
        except queue.Empty:
            return None
