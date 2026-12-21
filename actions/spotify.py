"""Control the Spotify desktop app (play, pause, skip, what's playing) over MPRIS.

No login and no network: this talks to the running Spotify app on the local D-Bus
session bus, the same way the media keys do. Only fixed method names are ever
called; nothing the user says (or Spotify reports) reaches the command line.
Track titles come from Spotify and are only spoken, never interpreted.
"""
from __future__ import annotations

import re
import time

from actions import runner
from actions.common import PREFIX, norm
from actions.types import Action, Args, Outcome, Risk

DEST = "org.mpris.MediaPlayer2.spotify"
PATH = "/org/mpris/MediaPlayer2"
_PLAYER = "org.mpris.MediaPlayer2.Player"
_METHODS = {"play": "Play", "pause": "Pause", "next": "Next", "previous": "Previous"}

_THING = r"(?:the |my |some )?(?:music|song|songs|track|playback|spotify)"
_PAUSE = re.compile(PREFIX + rf"(?:pause|stop) {_THING}(?: for now)?$|" + PREFIX + r"pause$")
_PLAY = re.compile(PREFIX + rf"(?:play|resume|continue|unpause) {_THING}$")
_NEXT = re.compile(PREFIX + r"(?:(?:play )?(?:the )?next (?:song|track)|skip(?: this| the| to the next)? (?:song|track)"
                   r"|skip to the next one)$")
_PREV = re.compile(PREFIX + r"(?:(?:play )?(?:the )?(?:previous|last) (?:song|track)"
                   r"|go back(?: a| one)? (?:song|track)|play (?:that|the) (?:last|previous) one)$")
_WHAT = re.compile(PREFIX + r"(?:what(?:'s| is) (?:this|that|the current) (?:song|track)(?: called)?"
                   r"|what song is (?:this|playing)|what(?:'s| is) playing(?: on spotify)?(?: right now)?"
                   r"|what am i listening to|who (?:sings|is singing|plays) this(?: song)?"
                   r"|what(?:'s| is) the name of this (?:song|track))$")


def parse(text: str) -> Args | None:
    t = norm(text)
    if _PAUSE.match(t):
        return {"op": "pause"}
    if _PLAY.match(t):
        return {"op": "play"}
    if _NEXT.match(t):
        return {"op": "next"}
    if _PREV.match(t):
        return {"op": "previous"}
    if _WHAT.match(t):
        return {"op": "now"}
    return None


def _call(method: str) -> runner.Result:
    return runner.run(["gdbus", "call", "--session", "--dest", DEST, "--object-path", PATH,
                       "--method", f"{_PLAYER}.{method}"])


def _get(prop: str) -> runner.Result:
    return runner.run(["gdbus", "call", "--session", "--dest", DEST, "--object-path", PATH,
                       "--method", "org.freedesktop.DBus.Properties.Get", _PLAYER, prop])


# gdbus prints GVariant text: <'Title'> or <"Don't"> for strings, <['A', 'B']> for lists
_STR = r"""(?:'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)")"""


def _unescape(s: str) -> str:
    return re.sub(r"\\(.)", r"\1", s)


def parse_metadata(text: str) -> tuple[str, str]:
    """(title, artists) from a gdbus Metadata dump; empty strings when absent."""
    title = ""
    if m := re.search(r"'xesam:title': <" + _STR + ">", text):
        title = _unescape(m.group(1) if m.group(1) is not None else m.group(2))
    artists = ""
    if m := re.search(r"'xesam:artist': <\[(.*?)\]>", text):
        names = [_unescape(a if a is not None else b) for a, b in re.findall(_STR, m.group(1))]
        artists = " and ".join(names[:2])
    return title[:120], artists[:120]


def running() -> bool:
    """Is the Spotify app on the session bus yet?"""
    r = runner.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.DBus",
                    "--object-path", "/org/freedesktop/DBus",
                    "--method", "org.freedesktop.DBus.NameHasOwner", DEST])
    return r.ok and "true" in r.stdout


BLOCKED = "blocked"


def _status() -> str | None:
    """Playing / Paused / Stopped, None if Spotify isn't there, or BLOCKED if its sandbox says no."""
    r = _get("PlaybackStatus")
    if not r.ok and ("AccessDenied" in r.stderr or "AppArmor" in r.stderr):
        return BLOCKED
    m = re.search(r"'(Playing|Paused|Stopped)'", r.stdout) if r.ok else None
    return m.group(1) if m else None


NOT_RUNNING = "Spotify isn't running. Say open Spotify first."
_EXPECT = {"play": "Playing", "pause": "Paused"}
sleep = time.sleep                                  # replaced in tests


def run(args: Args) -> Outcome:
    op = str(args["op"])
    status = _status()
    if status == BLOCKED:
        return Outcome("Spotify's sandbox won't let me control it.", ok=False,
                       cause="the Spotify snap blocks other programs from controlling it, so use song search "
                             "setup instead, or the Spotify deb or flatpak version")
    if status is None:
        return Outcome(NOT_RUNNING, ok=False, cause="the Spotify app isn't running")
    if op == "now":
        if status != "Playing":
            return Outcome("Nothing is playing right now." if status == "Stopped"
                           else "Spotify is paused.")
        meta = _get("Metadata")
        title, artists = parse_metadata(meta.stdout) if meta.ok else ("", "")
        if not title:
            return Outcome("Something is playing, but I can't read the title.")
        return Outcome(f"This is {title}" + (f" by {artists}." if artists else "."),
                       f"now playing: {title}")
    if not _call(_METHODS[op]).ok:
        return Outcome("I couldn't control Spotify.", ok=False, cause="Spotify didn't accept the command")
    if op in _EXPECT:                                # read it back: did the state really change?
        for _ in range(4):
            if _status() == _EXPECT[op]:
                break
            sleep(0.4)
        else:
            what = "start playing" if op == "play" else "pause"
            return Outcome(f"I asked Spotify, but it didn't {what}.", ok=False,
                           cause=f"Spotify still reports {(_status() or 'no status').lower()}; "
                                 "it may have nothing queued to play" if op == "play" else "it did not pause")
    words = {"play": "Playing.", "pause": "Paused.", "next": "Next song.", "previous": "Previous song."}
    return Outcome(words[op], f"spotify {op}")


ACTION = Action("spotify", Risk.SAFE, parse, run, ready=running)
