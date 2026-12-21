"""CPU cost of standby: the wake word detector listening on the real microphone.

    .venv/bin/python -m tools.measure_standby_cpu [seconds]

Reports this process's CPU use as % of ONE core (process_time covers all
threads). Run it with Bati itself closed for a clean number, otherwise you are
also measuring a second copy of whatever else is running.
"""
from __future__ import annotations

import sys
import threading
import time

import config
from wake import WakeDetector


def measure(seconds: float) -> tuple[float, float]:
    det = WakeDetector(config.WAKE_WORD, config.WAKE_THRESHOLD, config.WAKE_MODEL)
    stop = threading.Event()
    woke: list[bool] = []
    t = threading.Thread(target=lambda: woke.append(det.wait(stop.is_set)), daemon=True)
    t.start()
    time.sleep(3.0)                                   # settle: mic open, buffers warm
    cpu0, wall0 = time.process_time(), time.monotonic()
    time.sleep(seconds)
    cpu, wall = time.process_time() - cpu0, time.monotonic() - wall0
    stop.set()
    t.join(5)
    return 100.0 * cpu / wall, (1.0 if woke and woke[0] else 0.0)


if __name__ == "__main__":
    secs = float(sys.argv[1]) if len(sys.argv) > 1 else 30.0
    pct, woke = measure(secs)
    print(f"standby (wake word listening): {pct:.1f}% of one core over {secs:.0f}s"
          + ("   [it woke during the test]" if woke else ""))
