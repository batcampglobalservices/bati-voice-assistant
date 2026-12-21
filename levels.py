"""Read-only audio level feed for UIs (mic and speaker), values 0..1.

The voice modules write; nothing in the voice pipeline ever reads these.
"""
from __future__ import annotations

import math

import numpy as np

_FLOOR_DB = -52.0   # at/below this reads as 0
_RANGE_DB = 40.0    # this far above the floor reads as 1


class LevelMeter:
    def __init__(self) -> None:
        self._value = 0.0   # float assignment is atomic; no lock needed

    def set(self, value: float) -> None:
        self._value = value

    def get(self) -> float:
        return self._value


def level_of(samples: np.ndarray) -> float:
    """Loudness of an int16 block as 0..1 (RMS on a dB scale)."""
    if samples.size == 0:
        return 0.0
    x = samples.astype(np.float32) / 32768.0
    rms = float(np.sqrt(np.mean(x * x)))
    if rms <= 1e-7:
        return 0.0
    db = 20.0 * math.log10(rms)
    return min(1.0, max(0.0, (db - _FLOOR_DB) / _RANGE_DB))


mic = LevelMeter()
output = LevelMeter()
