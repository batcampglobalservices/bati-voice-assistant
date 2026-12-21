"""User-tunable switches, read from environment variables."""
import os
from pathlib import Path


def _load_env_file() -> None:
    """Read BATI_* settings from ~/.config/bati/bati.env (KEY=VALUE per line).

    This is how settings reach Bati when it is started from the app menu or at
    login, where there is no shell to export variables. Real environment
    variables always win over the file.
    """
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    try:
        lines = (base / "bati" / "bati.env").read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip("\"'")
        if key.startswith("BATI_") and key not in os.environ:
            os.environ[key] = value


_load_env_file()

# BATI_BARGE_IN: "auto" (default: only when echo cancellation is active),
#                "on" (always; use with headphones), "off".
BARGE_IN = os.environ.get("BATI_BARGE_IN", "auto").lower()
# BATI_ECHO_CANCEL=0 skips starting PipeWire echo cancellation.
ECHO_CANCEL = os.environ.get("BATI_ECHO_CANCEL", "1") != "0"

# Weather defaults. Asking "weather in <city>" always wins.
DEFAULT_CITY = os.environ.get("BATI_CITY", "").strip()
TEMP_UNIT = os.environ.get("BATI_TEMP_UNIT", "celsius").lower()   # or "fahrenheit"

# Web context budget handed to the LLM, in tokens. Smaller = faster answers on a
# CPU-only machine (prompt processing dominates the wait).
SEARCH_TOKENS = int(os.environ.get("BATI_SEARCH_TOKENS", "800"))

# BATI_PET=0 disables the floating desktop pet entirely.
PET = os.environ.get("BATI_PET", "1") != "0"

# Wake word (openWakeWord, runs fully offline).
# BATI_WAKE_WORD: one of the bundled models: hey_jarvis (default), alexa,
#                 hey_mycroft, hey_marvin.
# BATI_WAKE_MODEL: path to your own .onnx wake word model; overrides the above.
# BATI_WAKE_THRESHOLD: 0..1, higher = fewer false wakes but more misses.
# BATI_WAKE_CHIME=0 turns off the short beep after the wake word.
WAKE_WORD = os.environ.get("BATI_WAKE_WORD", "hey_jarvis").lower()
WAKE_MODEL = os.environ.get("BATI_WAKE_MODEL", "").strip()
WAKE_THRESHOLD = float(os.environ.get("BATI_WAKE_THRESHOLD", "0.5"))
WAKE_CHIME = os.environ.get("BATI_WAKE_CHIME", "1") != "0"

# Memory: what you asked Bati to remember ("remember that my dog is Max").
# BATI_MEMORY=0 turns it off. BATI_MEMORY_FILE overrides the location
# (default ~/.local/share/bati/memory.json).
MEMORY = os.environ.get("BATI_MEMORY", "1") != "0"
MEMORY_FILE = os.environ.get("BATI_MEMORY_FILE", "").strip()

# Voice actions (volume, system status, open apps, lock screen, timers).
# BATI_ACTIONS=0 turns them all off. BATI_APPS adds apps Bati may open, as
# "name=desktop-id" pairs, e.g. BATI_APPS="spotify=spotify,code=code".
ACTIONS = os.environ.get("BATI_ACTIONS", "1") != "0"
EXTRA_APPS = os.environ.get("BATI_APPS", "")
# BATI_APP_DISCOVERY=0 limits "open <app>" to a few built-in apps plus BATI_APPS;
# by default every launcher in your app menu can be opened by name.
APP_DISCOVERY = os.environ.get("BATI_APP_DISCOVERY", "1") != "0"

# How long Bati keeps listening in silence before a conversation ends and it
# goes back to standby (seconds; counted in 6 s listening windows).
SILENCE_TIMEOUT = float(os.environ.get("BATI_SILENCE_TIMEOUT", "18"))
# What Bati does when it hears the wake word: "chime" (default), "yes" (says
# "Yes?") or "none".
WAKE_REPLY = os.environ.get("BATI_WAKE_REPLY", "chime").lower()

# Screen awareness: read the text on screen when asked ("what's on my screen?").
# BATI_SCREEN=0 removes the feature (and its button) entirely.
SCREEN = os.environ.get("BATI_SCREEN", "1") != "0"
# Most characters of screen text handed to the model (about 4 chars per token).
SCREEN_CHARS = int(os.environ.get("BATI_SCREEN_CHARS", "1000"))

# Spotify song search ("play Bohemian Rhapsody"). Off unless you set your own Spotify
# app's Client ID (no secret needed), then run: .venv/bin/python -m actions.spotify_auth
# Needs Spotify Premium and internet. Transport controls ("pause", "next") work without it.
SPOTIFY_CLIENT_ID = os.environ.get("BATI_SPOTIFY_CLIENT_ID", "").strip()
