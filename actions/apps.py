"""Open a desktop application from a fixed allowlist.

Only names in ALIASES (plus any the user adds in BATI_APPS) can be opened. No
arguments, no URLs and no free text ever reach the command line: the program
started is always `gtk-launch <desktop-id>` with an id from this list.
"""
from __future__ import annotations

import difflib
import os
import re
import shlex
import time
from collections.abc import Callable, Mapping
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
                   r"(?P<app>[a-z][a-z ]{1,30}?)(?:\s+app(?:lication)?)?(?:\s+up)?$")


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


def _spoken(name: str) -> str:
    """'Visual Studio Code' -> 'visual studio code' (letters and single spaces only)."""
    return re.sub(r"\s+", " ", re.sub(r"[^a-z ]", " ", name.lower())).strip()


def discover(dirs: list[Path] | None = None) -> dict[str, str]:
    """Spoken name -> desktop id for every launcher the user can see in the app menu.

    Reads the plain-text .desktop files only; nothing in them is ever executed
    (we launch by id through gtk-launch). Hidden entries and odd ids are skipped.
    """
    found: dict[str, str] = {}
    for d in (dirs if dirs is not None else _data_dirs()):
        try:
            files = sorted((d / "applications").glob("*.desktop"))
        except OSError:
            continue
        for path in files:
            desktop_id = path.name.removesuffix(".desktop")
            if not _ID.match(desktop_id):
                continue
            try:
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            fields: dict[str, str] = {}
            in_entry = False
            for line in lines:
                line = line.strip()
                if line.startswith("["):
                    in_entry = line == "[Desktop Entry]"
                elif in_entry and "=" in line and not line.startswith("#"):
                    key, _, value = line.partition("=")
                    fields.setdefault(key.strip(), value.strip())      # unlocalised keys only
            if (fields.get("Type") != "Application" or "Exec" not in fields
                    or fields.get("NoDisplay", "").lower() == "true"
                    or fields.get("Hidden", "").lower() == "true"):
                continue
            name = _spoken(fields.get("Name", ""))
            if 2 <= len(name) <= 30:
                found.setdefault(name, desktop_id)       # first directory wins (user before system)
    return found


def resolve(spoken: str, table: Mapping[str, str], fuzzy: Mapping[str, str]) -> str | None:
    """Exact name, else the one app whose name starts or ends with what was said."""
    if spoken in table:
        return spoken
    if len(spoken) < 4:
        return None
    hits = {n for n in fuzzy if n.startswith(spoken + " ") or n.endswith(" " + spoken)}
    if len(hits) == 1:
        return hits.pop()
    # small hearing slips ("spotty fy" for Spotify): one clearly-closest app name, spaces ignored
    squashed = {n.replace(" ", ""): n for n in table if len(n) >= 5}
    close = difflib.get_close_matches(spoken.replace(" ", ""), list(squashed), n=2, cutoff=0.8)
    return squashed[close[0]] if len(close) == 1 else None


def _exec_program(exec_line: str) -> str:
    """Program name from an Exec= line: skips env, VAR=x, flatpak/snap wrappers and %U codes."""
    try:
        words = shlex.split(exec_line)
    except ValueError:
        return ""
    for w in words:
        if w in ("env", "run", "flatpak", "snap") or "=" in w or w.startswith(("-", "%")):
            continue
        return os.path.basename(w).lower()
    return ""


def process_names(desktop_id: str, dirs: list[Path] | None = None) -> set[str]:
    """Names a running instance of this app may go by (from its .desktop file)."""
    names = {p for p in re.split(r"[._-]", desktop_id.lower()) if len(p) >= 4} | {desktop_id.lower()}
    for d in (dirs if dirs is not None else _data_dirs()):
        path = d / "applications" / f"{desktop_id}.desktop"
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        fields = dict(l.partition("=")[::2] for l in lines if "=" in l and not l.startswith(("#", "[")))
        for value in (_exec_program(fields.get("Exec", "")), fields.get("StartupWMClass", "").lower(),
                      fields.get("TryExec", "").rsplit("/", 1)[-1].lower()):
            if len(value) >= 3:
                names.add(value)
        break
    return {n for n in names if n not in {"flatpak", "snap", "env", "python", "python3", "bash", "sh"}}


def process_running(names: set[str], proc: Path = Path("/proc")) -> bool:
    """Is any process's program (or a folder on its path, like /snap/spotify/99/...) one of `names`?"""
    me = os.getpid()
    for entry in proc.iterdir():
        if not entry.name.isdigit() or int(entry.name) == me:
            continue
        try:
            argv0 = (entry / "cmdline").read_bytes().split(b"\0", 1)[0].decode(errors="replace").lower()
        except OSError:
            continue
        parts = {p for p in argv0.split("/") if p}
        if parts & names or os.path.basename(argv0) in names:
            return True
    return False


def wait_for_app(desktop_id: str, seconds: float = 8.0, poll: float = 0.5,
                 sleep: Callable[[float], None] = time.sleep,
                 running: Callable[[set[str]], bool] = process_running) -> bool:
    """Poll until the app shows up as a running process. Launching is not the same as opening."""
    names = process_names(desktop_id)
    waited = 0.0
    while True:
        if running(names):
            return True
        if waited >= seconds:
            return False
        sleep(poll)
        waited += poll


def explain_launch_error(text: str) -> str:
    """A speakable reason from what the app printed, or ''."""
    t = text.lower()
    if any(k in t for k in ("authorization required", "cannot open display", "can't open display",
                            "no protocol specified", "could not connect to display")):
        return "it couldn't get permission to use the screen"
    if "not found" in t or "no such file" in t:
        return "its program file is missing"
    if "permission denied" in t:
        return "it was denied permission to start"
    return ""


def make_action(aliases: Mapping[str, str] | None = None,
                is_installed=installed, launch=runner.launch,
                discovered: Mapping[str, str] | None = None,
                extra: Mapping[str, str] | None = None,
                verify: Callable[[str], bool] | None = None,
                last_error: Callable[[], str] = lambda: "") -> Action:
    """`discovered` (from discover()) adds every installed app; it is off by default.
    `extra` (BATI_APPS) always wins."""
    table = dict(discovered or {})
    fuzzy = dict(table)
    for name, desktop_id in (DEFAULT_ALIASES if aliases is None else aliases).items():
        # a built-in guess (e.g. Ptyxis) must not hide the real app that is installed here
        if aliases is not None or name not in table or is_installed(desktop_id):
            table[name] = desktop_id
    table.update(extra or {})

    def parse(text: str) -> Args | None:
        m = _OPEN.match(norm(text))
        if not m:
            return None
        app = resolve(m.group("app").strip(), table, fuzzy)
        return {"app": app} if app else None               # unknown names are not our business

    def run(args: Args) -> Outcome:
        app = str(args["app"])
        desktop_id = table[app]
        if not _ID.match(desktop_id) or not is_installed(desktop_id):
            return Outcome(f"{app.title()} isn't installed here.", ok=False,
                           cause=f"{app} has no launcher on this computer")
        if not launch(["gtk-launch", desktop_id]):
            return Outcome(f"I couldn't open {app}.", ok=False, cause="the launch command wouldn't start")
        if verify is not None and not verify(desktop_id):
            why = explain_launch_error(last_error()) or "no matching program appeared within 8 seconds"
            return Outcome(f"I started {app}, but I don't see it running.", ok=False, cause=why)
        return Outcome(f"Opening {app}.", f"open {app}")

    return Action("apps.open", Risk.SAFE, parse, run)
