"""Take one screenshot and hand back its path; delete it with discard().

Wayland (GNOME): the XDG screenshot portal, via screen.portal_helper in a child
process. Other desktops: the first screenshot tool found (gnome-screenshot,
grim, scrot). The first portal use shows a desktop permission prompt that only
the user can answer.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from screen import portal_helper
from screen.types import ScreenFailed

log = logging.getLogger("bati.screen")
PORTAL_TIMEOUT = 60.0         # includes time for the user to answer the permission prompt
TOOL_TIMEOUT = 15.0
_FALLBACKS = (                 # (program, argv builder)
    ("gnome-screenshot", lambda out: ["gnome-screenshot", "-f", out]),
    ("grim", lambda out: ["grim", out]),
    ("scrot", lambda out: ["scrot", "-z", out]),
)
_MESSAGES = {
    portal_helper.DENIED: ("I wasn't allowed to take a screenshot. If your desktop showed a "
                           "permission prompt, allow it and ask me again."),
    portal_helper.UNAVAILABLE: "I can't reach the screenshot service on this desktop.",
    portal_helper.TIMEOUT: "The screenshot permission prompt timed out.",
}


def _scratch_dir() -> Path:
    """Memory-backed per-user dir when there is one (XDG_RUNTIME_DIR), mode 0700."""
    base = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
    path = Path(base) / "bati-screen"
    path.mkdir(mode=0o700, exist_ok=True)
    return path


def _portal() -> tuple[Path | None, int]:
    try:
        proc = subprocess.run([sys.executable, "-m", "screen.portal_helper", str(PORTAL_TIMEOUT)],
                              capture_output=True, text=True, timeout=PORTAL_TIMEOUT + 10,
                              cwd=Path(__file__).resolve().parent.parent)
    except subprocess.TimeoutExpired:
        return None, portal_helper.TIMEOUT
    if proc.returncode == portal_helper.OK and proc.stdout.strip():
        return Path(proc.stdout.strip().splitlines()[-1]), portal_helper.OK
    log.warning("screenshot helper exited %s: %s", proc.returncode, proc.stderr.strip()[-300:])
    return None, proc.returncode


def _tool() -> Path | None:
    out = _scratch_dir() / f"shot-{os.getpid()}-{int(time.time() * 1000)}.png"
    for program, argv in _FALLBACKS:
        if not shutil.which(program):
            continue
        try:
            subprocess.run(argv(str(out)), check=True, capture_output=True, timeout=TOOL_TIMEOUT)
        except (subprocess.SubprocessError, OSError):
            continue
        if out.is_file() and out.stat().st_size > 0:
            return out
    return None


def capture() -> Path:
    """Returns the screenshot's path. Raises ScreenFailed with a speakable reason."""
    wayland = bool(os.environ.get("WAYLAND_DISPLAY"))
    code = portal_helper.UNAVAILABLE
    if wayland:
        path, code = _portal()
        if path is not None:
            return path
        if code in (portal_helper.DENIED, portal_helper.TIMEOUT):
            raise ScreenFailed(_MESSAGES[code])        # the user said no: don't work around it
    path = _tool()
    if path is not None:
        return path
    raise ScreenFailed(_MESSAGES.get(code, "I couldn't take a screenshot."))


def _allowed_roots() -> list[Path]:
    roots = [Path(tempfile.gettempdir()), Path.home() / "Pictures"]
    if os.environ.get("XDG_RUNTIME_DIR"):
        roots.append(Path(os.environ["XDG_RUNTIME_DIR"]))
    return [r.resolve() for r in roots]


def discard(path: Path, max_age: float = 300.0) -> bool:
    """Delete a screenshot we just took. Refuses anything that is not a recent
    image inside a temp/runtime/Pictures folder, so a bad path can never make
    this delete something else."""
    try:
        real = path.resolve()
        fresh = time.time() - real.stat().st_mtime <= max_age
        inside = any(root == real.parent or root in real.parents for root in _allowed_roots())
        if real.is_file() and real.suffix.lower() in {".png", ".jpg", ".jpeg"} and fresh and inside:
            real.unlink()
            return True
    except OSError:
        pass
    return False
