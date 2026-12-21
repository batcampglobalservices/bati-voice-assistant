from collections.abc import Callable
from pathlib import Path

import numpy as np
import sounddevice as sd
from piper import PiperVoice

import audio_guard
import levels
from audio_route import route

MODEL_PATH = Path(__file__).parent / "voices" / "en_US-lessac-medium.onnx"
_voice = PiperVoice.load(str(MODEL_PATH))
_BLOCK_SECONDS = 0.05  # playback is written in 50 ms blocks so it can be cut fast


def synthesize(text: str) -> tuple[np.ndarray, int] | None:
    """Render text to (int16 samples, sample rate). CPU only, no playback."""
    chunks = list(_voice.synthesize(text))
    if not chunks:
        return None
    samples = np.concatenate([c.audio_int16_array for c in chunks])
    return samples, chunks[0].sample_rate


class Speaker:
    """One output stream kept open across sentences (no gaps between them)."""

    def __init__(self) -> None:
        self._stream: sd.OutputStream | None = None
        self._rate = 0

    def play(self, samples: np.ndarray, sample_rate: int,
             should_stop: Callable[[], bool] | None = None) -> int:
        """Blocking, stoppable playback. Returns how many samples were
        actually heard (written minus what is still buffered when cut)."""
        if self._stream is None or sample_rate != self._rate:
            self.close()
            with audio_guard.LOCK:             # see audio_guard: one open/close at a time
                self._stream = sd.OutputStream(
                    samplerate=sample_rate, channels=1, dtype="int16",
                    device=route.output_device)
                self._stream.start()
            self._rate = sample_rate
        stream = self._stream
        block = int(sample_rate * _BLOCK_SECONDS)
        written = 0
        for i in range(0, len(samples), block):
            if should_stop and should_stop():
                break
            part = samples[i:i + block]
            levels.output.set(levels.level_of(part))
            stream.write(part.reshape(-1, 1))
            written += len(part)
        if written >= len(samples):
            return written
        buffered = int(stream.latency * sample_rate)
        return max(0, written - buffered)

    def close(self, abort: bool = False) -> None:
        levels.output.set(0.0)
        if self._stream is None:
            return
        with audio_guard.LOCK:
            try:
                self._stream.abort() if abort else self._stream.stop()
            finally:
                self._stream.close()
                self._stream = None


def speak(text: str, should_stop: Callable[[], bool] | None = None) -> None:
    audio = synthesize(text)
    if audio:
        speaker = Speaker()
        speaker.play(*audio, should_stop=should_stop)
        speaker.close()


if __name__ == "__main__":
    speak("Hello, I am Bati. I can finally talk.")
