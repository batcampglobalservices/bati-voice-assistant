"""Start Bati at login (XDG autostart), straight into standby in the tray.

Writes ~/.config/autostart/bati.desktop, which GNOME, KDE, XFCE and others read
at login. Remove the file (or untick the box in Settings) to stop.
"""
from __future__ import annotations

import os
import shlex
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def entry_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "autostart" / "bati.desktop"


def _python(root: Path) -> str:
    venv = root / ".venv" / "bin" / "python"
    return str(venv) if venv.exists() else sys.executable


def content(root: Path = ROOT) -> str:
    exec_line = f"{shlex.quote(_python(root))} -m gui --standby"
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Name=Bati",
        "Comment=Offline voice assistant (starts in standby, waiting for the wake word)",
        f"Exec={exec_line}",
        f"Path={root}",
        "Icon=bati",
        "Terminal=false",
        "NoDisplay=true",
        "StartupNotify=false",
        "X-GNOME-Autostart-enabled=true",
        "X-GNOME-Autostart-Delay=5",     # let the desktop and audio finish starting
        "",
    ])


def is_enabled() -> bool:
    return entry_path().is_file()


def enable(root: Path = ROOT) -> Path:
    path = entry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content(root), encoding="utf-8")
    return path


def disable() -> None:
    try:
        entry_path().unlink()
    except FileNotFoundError:
        pass


if __name__ == "__main__":      # python -m gui.autostart enable|disable|status
    action = sys.argv[1] if len(sys.argv) > 1 else "status"
    if action == "enable":
        print("Enabled:", enable())
    elif action == "disable":
        disable()
        print("Disabled.")
    else:
        print("enabled" if is_enabled() else "disabled", entry_path())
