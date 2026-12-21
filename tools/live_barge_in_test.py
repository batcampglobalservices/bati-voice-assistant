"""Live barge-in test. Speakers play Bati (through the echo-cancelled sink) and,
later, a second voice (straight to the raw speakers) that acts as the user.

Run:  python -m tools.live_barge_in_test [--no-aec]
"""
import dataclasses
import subprocess
import sys
import threading
import time
import wave

import numpy as np

import config

if "--no-aec" in sys.argv:
    config.ECHO_CANCEL = False
    config.BARGE_IN = "on"
from core.assistant import Assistant
from core.backends import load_backends
import tts

BATI = ["The migration of monarch butterflies is one of the most remarkable "
        "journeys in the insect world.",
        "Each autumn millions of them travel thousands of kilometres south "
        "to the mountains of Mexico.",
        "Remarkably, no single butterfly makes the whole round trip.",
        "It takes several generations to complete the cycle.",
        "Scientists still study how they navigate."]
USER = "Hold on, I have a different question about the weather tomorrow."
SINK = "alsa_output.pci-0000_00_1f.3.analog-stereo"
WAV = "/tmp/claude-1000/s/873820307866/scratchpad/user.wav"


def make_user_wav() -> None:
    samples, rate = tts.synthesize(USER)
    with wave.open(WAV, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(samples.tobytes())


def scenario(name: str, backends, user_at: float | None) -> None:
    events: list = []
    assistant = Assistant(events.append, loader=lambda: backends)
    trigger_t: list[float] = []
    t0 = time.monotonic()
    real_start = backends.start_barge_in

    def start_monitor():
        m = real_start()
        def watch():
            while not trigger_t and time.monotonic() - t0 < 30:
                if m.triggered():
                    trigger_t.append(time.monotonic() - t0)
                time.sleep(0.01)
        threading.Thread(target=watch, daemon=True).start()
        return m

    b = dataclasses.replace(backends, start_barge_in=start_monitor,
                            reply=lambda _t: iter(BATI))
    if user_at is not None:
        threading.Timer(user_at, lambda: subprocess.run(
            ["pw-play", f"--target={SINK}", WAV])).start()
    if user_at is None:  # control: nothing should interrupt, so cap the run
        threading.Timer(11, assistant.stop).start()
    t0 = time.monotonic()
    heard = assistant._speak(b, b.reply("x"), barge_in=True)
    print(f"[{name}] trigger at {trigger_t[0]:.2f}s" if trigger_t
          else f"[{name}] no trigger", end="")
    if user_at is not None and trigger_t:
        print(f" (user started {user_at:.1f}s -> reaction {trigger_t[0]-user_at:.2f}s)", end="")
    print(f"\n   transcribed interruption: {heard!r}")
    print(f"   history keeps: {b.record_reply.__self__.history[-1]['content'][:90]!r}"
          if hasattr(b.record_reply, '__self__') and b.record_reply.__self__.history else "")


if __name__ == "__main__":
    make_user_wav()
    backends = load_backends()
    print("INFO:", backends.info)
    scenario("control: Bati alone", backends, None)
    time.sleep(2)
    scenario("user interrupts at 3.0s", backends, 3.0)
    backends.close()
