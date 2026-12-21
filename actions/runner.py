"""The only place Bati starts other programs.

* argv is always a list and shell=False, so nothing is ever interpreted by a shell
* the program must be on a short allowlist
* a trimmed environment, a timeout, and captured output
"""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass

# gdbus (Spotify transport) and systemd-run/systemctl (alarms) are only ever called
# from actions/spotify.py and actions/alarms.py with fixed argv templates.
ALLOWED_PROGRAMS = frozenset({"wpctl", "gtk-launch", "loginctl", "gdbus", "systemd-run",
                              "systemctl"})
_ENV_KEEP = ("PATH", "HOME", "LANG", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS",
             "DISPLAY", "WAYLAND_DISPLAY", "XDG_SESSION_ID", "XDG_SESSION_TYPE",
             "XDG_DATA_DIRS", "XDG_CURRENT_DESKTOP",
             # GUI apps started from here: Electron and snap apps (Spotify, Chrome, VS Code)
             # run on X11/Xwayland and silently fail to open without XAUTHORITY
             "XAUTHORITY", "XDG_SESSION_DESKTOP", "XDG_DATA_HOME", "XDG_CONFIG_HOME",
             "XDG_CONFIG_DIRS", "USER", "LOGNAME")


class NotAllowed(Exception):
    pass


@dataclass(frozen=True)
class Result:
    ok: bool
    stdout: str


def _env() -> dict[str, str]:
    return {k: os.environ[k] for k in _ENV_KEEP if k in os.environ}


def _check(argv: list[str]) -> None:
    if not argv or not all(isinstance(a, str) for a in argv):
        raise NotAllowed("argv must be a non-empty list of strings")
    if argv[0] not in ALLOWED_PROGRAMS:
        raise NotAllowed(f"program not allowed: {argv[0]!r}")


def run(argv: list[str], timeout: float = 5.0) -> Result:
    """Run an allowlisted program and wait for it."""
    _check(argv)
    try:
        done = subprocess.run(argv, shell=False, capture_output=True, text=True,
                              timeout=timeout, env=_env(), stdin=subprocess.DEVNULL)
    except (subprocess.TimeoutExpired, OSError):
        return Result(False, "")
    return Result(done.returncode == 0, done.stdout.strip())


def launch(argv: list[str]) -> bool:
    """Start an allowlisted program detached (it outlives Bati)."""
    _check(argv)
    try:
        subprocess.Popen(argv, shell=False, env=_env(), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return True
    except OSError:
        return False
