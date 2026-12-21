"""Live wake word meter: shows the score of the configured model while you talk.

Use it to try a custom model and pick a threshold:

    BATI_WAKE_MODEL=models/hey_bati.onnx .venv/bin/python -m tools.wake_scores

Say the phrase a few times at normal volume, then talk normally, play music, etc.
A good threshold sits above the scores from everything that is NOT the phrase
and below the scores from the phrase. Nothing is recorded or saved.
"""
from __future__ import annotations

import time

import numpy as np

import config
from audio_in import MicStream
from wake import FRAME_SAMPLES, WakeDetector


def main(seconds: float = 60.0) -> None:
    det = WakeDetector(config.WAKE_WORD, config.WAKE_THRESHOLD, config.WAKE_MODEL)
    canceller = None
    if config.ECHO_CANCEL:                      # test the SAME mic path the app listens through
        from echo_cancel import EchoCanceller
        canceller = EchoCanceller()
        active, reason = canceller.start()
        print(f"Microphone: {'echo-cancelled (' + reason + ')' if active else 'plain (' + reason + ')'}")
    try:
        _listen(det, seconds)
    finally:
        if canceller:
            canceller.stop()


def _listen(det: WakeDetector, seconds: float) -> None:
    print(f"Listening for “{det.phrase}” (threshold {det.threshold:.2f}) for {seconds:.0f}s. Ctrl+C to stop.")
    pending = np.zeros(0, dtype=np.int16)
    peak, wakes, last = 0.0, 0, time.time()
    end = last + seconds
    with MicStream() as mic:
        while time.time() < end:
            chunk = mic.read(0.2)
            if chunk is None:
                continue
            pending = np.concatenate([pending, chunk])
            while len(pending) >= FRAME_SAMPLES:
                frame, pending = pending[:FRAME_SAMPLES], pending[FRAME_SAMPLES:]
                woke = det.feed(frame)
                peak = max(peak, det.last_score)
                wakes += woke
                if woke:
                    print(f"  WAKE  score {det.last_score:.2f}")
            if time.time() - last >= 1.0:
                bar = "#" * int(peak * 40)
                print(f"  peak last second {peak:.2f} {bar}")
                peak, last = 0.0, time.time()
    print(f"Done. {wakes} wake(s).")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
