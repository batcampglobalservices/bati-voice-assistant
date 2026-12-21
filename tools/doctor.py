"""Check that this machine can really run Bati:  .venv/bin/python tools/doctor.py

Prints one line per check. Required problems make it exit 1; optional ones are just noted.
"""
from __future__ import annotations

import importlib
import json
import os
import shutil
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

MODEL = "qwen2.5:3b"
MODULES = {"faster_whisper": "speech recognition", "piper": "voice", "openwakeword": "wake word",
           "sounddevice": "microphone and speaker", "webrtcvad": "voice detection",
           "PySide6": "window and tray", "ollama": "language model client"}
REQUIRED_TOOLS = {"gtk-launch": "open apps (libgtk-3-bin)", "wpctl": "volume (wireplumber)",
                  "notify-send": "alarm notifications (libnotify-bin)", "gdbus": "Spotify and system calls (libglib2.0-bin)",
                  "systemd-run": "alarms (systemd)", "loginctl": "lock screen (systemd)"}
Check = tuple[bool, str, str]          # (ok, what, detail)


def check_modules() -> list[Check]:
    out = []
    for name, what in MODULES.items():
        try:
            importlib.import_module(name)
            out.append((True, what, name))
        except Exception as exc:  # noqa: BLE001
            out.append((False, what, f"cannot import {name}: {type(exc).__name__}"))
    return out


def check_voice(root: Path = ROOT) -> Check:
    files = [root / "voices" / f"en_US-lessac-medium.onnx{s}" for s in ("", ".json")]
    missing = [f.name for f in files if not f.is_file()]
    return (not missing, "voice model", "found" if not missing else f"missing {', '.join(missing)}; rerun install.sh")


def model_listed(tags: dict, model: str = MODEL) -> bool:
    return any(m.get("name") == model or m.get("model") == model for m in tags.get("models", []))


def check_ollama(fetch=None) -> Check:
    fetch = fetch or (lambda: json.load(urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=3)))
    try:
        tags = fetch()
    except Exception:  # noqa: BLE001
        return False, "language model", "Ollama isn't answering; try: sudo systemctl start ollama"
    if not model_listed(tags):
        return False, "language model", f"Ollama is up but {MODEL} isn't installed; run: ollama pull {MODEL}"
    return True, "language model", f"{MODEL} ready"


def check_tools(which=shutil.which) -> list[Check]:
    return [(which(t) is not None, what, t if which(t) else f"{t} not found") for t, what in REQUIRED_TOOLS.items()]


def check_audio() -> list[Check]:
    try:
        import sounddevice as sd
        devices = sd.query_devices()
    except Exception as exc:  # noqa: BLE001
        return [(False, "audio", f"cannot list audio devices: {type(exc).__name__}")]
    has_in = any(d["max_input_channels"] > 0 for d in devices)
    has_out = any(d["max_output_channels"] > 0 for d in devices)
    return [(has_in, "microphone", "found" if has_in else "no input device"),
            (has_out, "speaker", "found" if has_out else "no output device")]


def optional_notes(env=os.environ, home: Path = Path.home()) -> list[str]:
    notes = []
    if not (env.get("BATI_SPOTIFY_CLIENT_ID") or "BATI_SPOTIFY_CLIENT_ID" in _env_file(home)):
        notes.append("Spotify song search is off (optional): set BATI_SPOTIFY_CLIENT_ID, then run: "
                     ".venv/bin/python -m actions.spotify_auth")
    elif not (home / ".config" / "bati" / "spotify.json").is_file():
        notes.append("Spotify client ID is set but you haven't logged in: .venv/bin/python -m actions.spotify_auth")
    if env.get("XDG_SESSION_TYPE") == "wayland" and not shutil.which("gnome-screenshot"):
        notes.append("Screen reading may need gnome-screenshot (optional): sudo apt install gnome-screenshot")
    return notes


def _env_file(home: Path) -> str:
    try:
        return (home / ".config" / "bati" / "bati.env").read_text()
    except OSError:
        return ""


def run_all() -> int:
    checks: list[Check] = [*check_modules(), check_voice(), check_ollama(), *check_tools(), *check_audio()]
    for ok, what, detail in checks:
        print(f"  {'✓' if ok else '✗'} {what}: {detail}")
    for note in optional_notes():
        print(f"  · {note}")
    failed = [c for c in checks if not c[0]]
    print("\nAll good. Bati is ready." if not failed else f"\n{len(failed)} problem(s) above need fixing.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(run_all())
