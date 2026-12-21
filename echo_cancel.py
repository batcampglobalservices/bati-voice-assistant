"""Optional PipeWire echo cancellation, so Bati can be interrupted on speakers.

Starts desktop/bati-aec.conf as a child `pipewire -c` process (WebRTC AEC).
It adds a virtual mic + speaker pair; nothing permanent is configured and the
process dies with Bati. If anything is missing we just report failure and
Bati runs without echo cancellation.
"""
from __future__ import annotations

import ctypes
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

import sounddevice as sd

import audio_guard
from audio_route import route

CONF = Path(__file__).parent / "desktop" / "bati-aec.conf"
SOURCE_NAME = "bati_ec_source"
SINK_NAME = "bati_ec_sink"


def _die_with_parent() -> None:
    ctypes.CDLL("libc.so.6").prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG


def _find_devices() -> tuple[int, int] | None:
    # PortAudio only lists devices that existed when it was initialised.
    found: dict[str, int] = {}
    with audio_guard.LOCK:
        sd._terminate()
        sd._initialize()
        devices = list(enumerate(sd.query_devices()))
    for i, dev in devices:
        if dev["name"] == SOURCE_NAME and dev["max_input_channels"]:
            found["in"] = i
        elif dev["name"] == SINK_NAME and dev["max_output_channels"]:
            found["out"] = i
    return (found["in"], found["out"]) if len(found) == 2 else None


class EchoCanceller:
    """The child is spawned from a dedicated long-lived thread because Linux
    ties 'die with parent' to the spawning *thread*, not the process."""

    def __init__(self) -> None:
        self._proc: subprocess.Popen | None = None
        self._stop = threading.Event()
        self._host: threading.Thread | None = None

    def _host_main(self, spawned: threading.Event) -> None:
        try:
            self._proc = subprocess.Popen(
                ["pipewire", "-c", str(CONF)], stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, preexec_fn=_die_with_parent)
        finally:
            spawned.set()
        self._stop.wait()
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._proc.kill()

    def start(self, timeout: float = 6.0) -> tuple[bool, str]:
        """Returns (active, human-readable reason). Call before opening streams."""
        if not shutil.which("pipewire"):
            return False, "PipeWire not found"
        if not CONF.exists():
            return False, f"missing {CONF.name}"
        spawned = threading.Event()
        self._host = threading.Thread(target=self._host_main, args=(spawned,),
                                      name="bati-aec", daemon=True)
        self._host.start()
        spawned.wait(5)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._proc is None or self._proc.poll() is not None:
                self.stop()
                return False, "echo-cancel process exited"
            devices = _find_devices()
            if devices:
                route.input_device, route.output_device = devices
                route.echo_cancelled = True
                return True, "PipeWire WebRTC echo cancellation"
            time.sleep(0.4)
        self.stop()
        return False, "echo-cancel devices did not appear"

    def stop(self) -> None:
        route.input_device = route.output_device = None
        route.echo_cancelled = False
        self._stop.set()
        if self._host:
            self._host.join(timeout=5)
        self._host = None
