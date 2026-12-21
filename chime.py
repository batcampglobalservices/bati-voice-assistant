"""A short, soft two-note beep that says "I heard you"."""
from __future__ import annotations

import numpy as np
import sounddevice as sd

import audio_guard
from audio_route import route

RATE = 22050


def tone() -> np.ndarray:
    """~0.22 s: a rising two-note beep with fades so it never clicks."""
    parts = []
    for freq, secs in ((784.0, 0.10), (1175.0, 0.12)):
        t = np.arange(int(RATE * secs)) / RATE
        env = np.minimum(1.0, np.minimum(t / 0.01, (secs - t) / 0.03))
        parts.append(np.sin(2 * np.pi * freq * t) * env)
    return (np.concatenate(parts) * 0.22 * 32767).astype(np.int16)


def play() -> None:
    """Play the beep and wait for it. (An explicit stream, not sd.play(): the
    latter opens and closes its stream outside our lock.)"""
    samples = tone().reshape(-1, 1)
    with audio_guard.LOCK:
        stream = sd.OutputStream(samplerate=RATE, channels=1, dtype="int16",
                                 device=route.output_device)
        stream.start()
    try:
        stream.write(samples)
    finally:
        with audio_guard.LOCK:
            try:
                stream.stop()                  # lets the last of the beep play out
            finally:
                stream.close()
