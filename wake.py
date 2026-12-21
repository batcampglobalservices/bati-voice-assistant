"""Wake word detection with openWakeWord (offline, ONNX, CPU).

WakeDetector.feed() is a pure "one frame in, yes/no out" step so it can be
tested on recorded audio; wait() wraps it around the live microphone.
"""
from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np

from audio_in import SAMPLE_RATE, MicStream

log = logging.getLogger("bati.wake")
NEAR_MISS = 0.15                # a score this high but under the threshold is worth a log line
FRAME_SAMPLES = 1280            # openWakeWord works on 80 ms frames at 16 kHz
WARMUP_FRAMES = 6               # ignore the first 0.5 s after the mic opens
_MODEL_DIR_NAME = "resources/models"


def bundled_models() -> dict[str, Path]:
    """name -> path for every wake word model shipped with openWakeWord."""
    import openwakeword
    directory = Path(openwakeword.__file__).parent / _MODEL_DIR_NAME
    skip = {"melspectrogram", "embedding_model", "silero_vad"}
    found: dict[str, Path] = {}
    for path in sorted(directory.glob("*.onnx")):
        name = path.stem.rsplit("_v", 1)[0]
        if name not in skip:
            found[name] = path
    return found


def resolve_model(name: str, custom_path: str = "") -> tuple[Path, str]:
    """Return (model file, spoken phrase). Raises ValueError for unknown names."""
    if custom_path:
        path = Path(custom_path).expanduser()
        if not path.is_file():
            raise ValueError(f"BATI_WAKE_MODEL not found: {path}")
        return path, path.stem.rsplit("_v", 1)[0].replace("_", " ")
    models = bundled_models()
    if name not in models:
        raise ValueError(f"Unknown wake word '{name}'. Choose one of: "
                         + ", ".join(sorted(models)))
    return models[name], name.replace("_", " ")


class WakeDetector:
    def __init__(self, name: str = "hey_jarvis", threshold: float = 0.5,
                 custom_path: str = "") -> None:
        from openwakeword.model import Model
        path, self.phrase = resolve_model(name, custom_path)
        self.threshold = threshold
        self._model = Model(wakeword_model_paths=[str(path)])
        self._key = next(iter(self._model.models))
        self._blank_features = self._model.preprocessor.feature_buffer.copy()
        self.last_score = 0.0
        self._last_note = -10.0

    def note_score(self, score: float, now: float | None = None) -> None:
        """Log (at most once a second) when something sounded a bit like the wake word but
        not enough. Only a number is logged, never audio. If you say the phrase and see
        near-misses here, lower the sensitivity threshold; if you see nothing, the mic is the issue."""
        now = time.monotonic() if now is None else now
        if NEAR_MISS <= score < self.threshold and now - self._last_note >= 1.0:
            self._last_note = now
            log.info("WAKE near miss: score %.2f, needs %.2f", score, self.threshold)

    def set_threshold(self, value: float) -> None:
        """Change sensitivity live: lower = wakes more easily (more false wakes)."""
        self.threshold = min(0.95, max(0.05, float(value)))

    def reset(self) -> None:
        """Forget ALL buffered audio, so the phrase that just woke us (or the
        end of a conversation) can't trigger a second wake.

        openWakeWord's own Model.reset() only clears the score history; the
        audio features it scores from live in the preprocessor, so clear those
        too.
        """
        pre = self._model.preprocessor
        pre.raw_data_buffer.clear()
        pre.melspectrogram_buffer = np.ones((76, 32))
        pre.accumulated_samples = 0
        pre.feature_buffer = self._blank_features.copy()
        self._model.reset()
        self.last_score = 0.0

    def feed(self, frame: np.ndarray) -> bool:
        """One 1280-sample int16 frame. True if the wake word was just heard."""
        score = float(self._model.predict(frame)[self._key])
        self.last_score = score
        self.note_score(score)
        return score >= self.threshold

    def wait(self, should_stop: Callable[[], bool]) -> bool:
        """Listen on the microphone until the wake word (True) or should_stop
        (False). The mic is released before this returns."""
        self.reset()
        pending = np.zeros(0, dtype=np.int16)
        seen = 0
        worst, last_warn = 0, -60.0
        with MicStream() as mic:
            log.info("WAKE listening (threshold %.2f)", self.threshold)
            try:
                while not should_stop():
                    chunk = mic.read(timeout=0.2)
                    if chunk is None:
                        continue
                    backlog = getattr(mic, "backlog", 0)         # diagnostics must never break listening
                    worst = max(worst, backlog)
                    now = time.monotonic()
                    if backlog > 20 and now - last_warn > 30:     # > 0.6 s behind real time
                        last_warn = now
                        log.warning("WAKE listener is %d ms behind the microphone (CPU busy?)",
                                    backlog * 30)
                    pending = np.concatenate([pending, chunk])
                    while len(pending) >= FRAME_SAMPLES:
                        frame, pending = pending[:FRAME_SAMPLES], pending[FRAME_SAMPLES:]
                        seen += 1
                        if self.feed(frame) and seen > WARMUP_FRAMES:
                            log.info("WAKE heard: score %.2f", self.last_score)
                            return True
            finally:
                dropped = getattr(mic, "dropped", 0)
                if dropped or worst > 20:
                    log.warning("WAKE audio trouble: %d frames dropped, worst backlog %d ms",
                                dropped, worst * 30)
        return False


def duration_of(samples: int) -> float:
    return samples / SAMPLE_RATE
