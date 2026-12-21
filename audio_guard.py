"""One lock for every PortAudio stream open / start / stop / close.

On PipeWire/PulseAudio, PortAudio's backend shares a single libpulse
"threaded mainloop". When two threads start or stop streams at the same
instant (barge-in opening the microphone while the speaker is opening for the
next reply), libpulse trips an internal assertion
("m->n_waiting > 0 ... pa_threaded_mainloop_wait") and aborts the WHOLE
process: Bati vanishes with no Python error. Taking this lock around every
stream lifecycle call makes them happen one at a time.

Hold it only for the open/start and stop/close calls, never while reading,
writing or waiting.
"""
from __future__ import annotations

import threading

LOCK = threading.RLock()
