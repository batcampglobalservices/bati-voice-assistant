from collections.abc import Callable

import numpy as np
from faster_whisper import WhisperModel

from audio_in import FRAME_MS, MicStream
from vad import Endpointer

_model = WhisperModel("base.en", device="cpu", compute_type="int8")


def record_until_silence(
    max_seconds: float = 15.0,
    silence_ms: int = 800,
    start_timeout: float = 6.0,
    aggressiveness: int = 2,
    should_stop: Callable[[], bool] | None = None,
) -> np.ndarray:
    """Wait for speech, record it, and stop once the user goes quiet.

    Returns an empty array if no speech starts within start_timeout.
    """
    endpointer = Endpointer(silence_ms, aggressiveness)
    max_frames = int(max_seconds * 1000 / FRAME_MS)
    start_limit = int(start_timeout * 1000 / FRAME_MS)
    elapsed = 0

    with MicStream() as mic:
        while elapsed < max_frames and not endpointer.done:
            if should_stop and should_stop():
                return np.zeros(0, dtype=np.float32)
            frame = mic.read()
            if frame is None:
                continue
            elapsed += 1
            endpointer.feed(frame)
            if not endpointer.started and elapsed >= start_limit:
                return np.zeros(0, dtype=np.float32)
    return endpointer.audio()


def transcribe(audio: np.ndarray) -> str:
    if audio.size == 0:
        return ""
    segments, _ = _model.transcribe(audio, language="en", beam_size=1,
                                    vad_filter=True)
    return " ".join(s.text.strip() for s in segments).strip()


if __name__ == "__main__":
    print("Speak now (I'll stop when you go quiet)...")
    print("Heard:", transcribe(record_until_silence()))
