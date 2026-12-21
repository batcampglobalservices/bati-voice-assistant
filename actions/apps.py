"""Open a desktop application from a fixed allowlist.

Only names in ALIASES (plus any the user adds in BATI_APPS) can be opened. No
arguments, no URLs and no free text ever reach the command line: the program
started is always `gtk-launch <desktop-id>` with an id from this list.
"""
from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path

from actions import runner
from actions.common import PREFIX, norm
from actions.types import Action, Args, Outcome, Risk

DEFAULT_ALIASES: dict[str, str] = {
    "files": "org.gnome.Nautilus", "file manager": "org.gnome.Nautilus",
    "terminal": "org.gnome.Ptyxis", "calculator": "org.gnome.Calculator",
    "text editor": "org.gnome.TextEditor", "settings": "org.gnome.Settings",
    "chrome": "google-chrome", "browser": "google-chrome", "firefox": "firefox",
}
_ID = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
_OPEN = re.compile(PREFIX + r"(?:open|launch|start|run)\s+(?:up\s+)?(?:the\s+|my\s+)?"
                   r"(?P<app>[a-z][a-z ]{1,30}?)(?:\s+app(?:lication)?)?$")


def parse_extra(spec: str) -> dict[str, str]:
    """BATI_APPS='spotify=spotify,code=code': extra apps the user allows."""
    extra: dict[str, str] = {}
    for item in spec.split(","):
        name, _, desktop_id = item.partition("=")
        name, desktop_id = name.strip().lower(), desktop_id.strip().removesuffix(".desktop")
        if re.fullmatch(r"[a-z][a-z ]{1,30}", name) and _ID.match(desktop_id):
            extra[name] = desktop_id
    return extra


def _data_dirs() -> list[Path]:
    home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    dirs = os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")
    extra = [Path("/var/lib/flatpak/exports/share"), Path("/var/lib/snapd/desktop"),
             home / "flatpak/exports/share"]
    return [home, *(Path(d) for d in dirs if d), *extra]


def installed(desktop_id: str, dirs: list[Path] | None = None) -> bool:
    return any((d / "applications" / f"{desktop_id}.desktop").is_file()
               for d in (dirs if dirs is not None else _data_dirs()))


def make_action(aliases: Mapping[str, str] | None = None,
                is_installed=installed, launch=runner.launch) -> Action:
    table = dict(DEFAULT_ALIASES if aliases is None else aliases)

    def parse(text: str) -> Args | None:
        m = _OPEN.match(norm(text))
        if not m:
            return None
        app = m.group("app").strip()
        return {"app": app} if app in table else None      # unknown names are not our business

    def run(args: Args) -> Outcome:
        app = str(args["app"])
        desktop_id = table[app]
        if not _ID.match(desktop_id) or not is_installed(desktop_id):
            return Outcome(f"{app.title()} isn't installed here.")
        if not launch(["gtk-launch", desktop_id]):
            return Outcome(f"I couldn't open {app}.")
        return Outcome(f"Opening {app}.", f"open {app}")

    return Action("apps.open", Risk.SAFE, parse, run)
