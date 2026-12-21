"""The only place Bati starts other programs.

* argv is always a list and shell=False, so nothing is ever interpreted by a shell
* the program must be on a short allowlist
* a trimmed environment, a timeout, and captured output
"""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

# gdbus (Spotify transport) and systemd-run/systemctl (alarms) are only ever called
# from actions/spotify.py and actions/alarms.py with fixed argv templates.
# xdg-open is only used by spotify_search with a spotify:search: link built from letters/digits.
ALLOWED_PROGRAMS = frozenset({"wpctl", "gtk-launch", "loginctl", "gdbus", "systemd-run",
                              "systemctl", "xdg-open"})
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
    stderr: str = ""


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
    return Result(done.returncode == 0, done.stdout.strip(), (done.stderr or "").strip()[:400])   # the error name is at the START


def _err_path() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "bati" / "launch.err"


def last_launch_error(limit: int = 400) -> str:
    """The tail of what the last launched program printed to stderr ('' if nothing)."""
    try:
        return _err_path().read_text(encoding="utf-8", errors="replace")[-limit:].strip()
    except OSError:
        return ""


def launch(argv: list[str]) -> bool:
    """Start an allowlisted program detached (it outlives Bati). Its stderr goes to a private
    file so a failure can be explained afterwards instead of vanishing."""
    _check(argv)
    try:
        path = _err_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        err = open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w")   # noqa: SIM115
    except OSError:
        err = subprocess.DEVNULL                                    # type: ignore[assignment]
    try:
        subprocess.Popen(argv, shell=False, env=_env(), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=err, start_new_session=True)
        return True
    except OSError:
        return False
    finally:
        if err is not subprocess.DEVNULL:
            err.close()
