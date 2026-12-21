"""Control the Spotify desktop app (play, pause, skip, what's playing) over MPRIS.

No login and no network: this talks to the running Spotify app on the local D-Bus
session bus, the same way the media keys do. Only fixed method names are ever
called; nothing the user says (or Spotify reports) reaches the command line.
Track titles come from Spotify and are only spoken, never interpreted.
"""
from __future__ import annotations

import re
import time
from collections.abc import Callable

from actions import runner
from actions.common import PREFIX, norm
from actions.spotify_api import SpotifyError
from actions.types import Action, Args, Outcome, Risk

DEST = "org.mpris.MediaPlayer2.spotify"
PATH = "/org/mpris/MediaPlayer2"
_PLAYER = "org.mpris.MediaPlayer2.Player"
_METHODS = {"play": "Play", "pause": "Pause", "next": "Next", "previous": "Previous"}

_THING = r"(?:the |my |some )?(?:music|song|songs|track|playback|spotify)"
_PAUSE = re.compile(PREFIX + rf"(?:pause|stop) {_THING}(?: for now)?$|" + PREFIX + r"pause$")
_PLAY = re.compile(PREFIX + rf"(?:play|resume|continue|unpause) {_THING}$")
_PLAY_BARE = re.compile(PREFIX + r"(?:play|resume|continue|unpause)"
                        r"(?: (?:it|that|this|(?:the |this |that )?(?:current |same |last )?(?:song|track)|where i left off))?"
                        r"(?: again)?$")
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
    if _PLAY.match(t) or _PLAY_BARE.match(t):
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
NO_ANSWER = "no answer"


def _status() -> str | None:
    """Playing / Paused / Stopped, None if Spotify isn't there, or BLOCKED if its sandbox says no."""
    r = _get("PlaybackStatus")
    if not r.ok and ("AccessDenied" in r.stderr or "AppArmor" in r.stderr):
        return BLOCKED
    if not r.ok and running():                       # it is on the bus but won't talk to us
        return NO_ANSWER
    m = re.search(r"'(Playing|Paused|Stopped)'", r.stdout) if r.ok else None
    return m.group(1) if m else None


NOT_RUNNING = "Spotify isn't running. Say open Spotify first."
_EXPECT = {"play": "Playing", "pause": "Paused"}
sleep = time.sleep                                  # replaced in tests


def _run_web(op: str, web) -> Outcome:
    """The same commands through Spotify's Web API (used when the app's sandbox blocks MPRIS)."""
    try:
        if op == "now":
            state = web.state()
            if state is None:
                return Outcome("Nothing is playing right now.")
            if not state["is_playing"]:
                return Outcome("Spotify is paused.")
            if not state["title"]:
                return Outcome("Something is playing, but I can't read the title.")
            by = f" by {state['artists']}." if state["artists"] else "."
            return Outcome(f"This is {state['title']}{by}", f"now playing: {state['title']}")
        web.transport(op)
        if op in _EXPECT:                                # read it back, as with the local route
            want = op == "play"
            for _ in range(4):
                sleep(0.8)
                state = web.state()
                if state is not None and state["is_playing"] is want:
                    break
            else:
                return Outcome(f"I asked Spotify, but it didn't {'start playing' if want else 'pause'}.",
                               ok=False, cause="Spotify accepted the request but its state didn't change")
    except SpotifyError as exc:
        return Outcome(str(exc), ok=False, cause=str(exc))
    words = {"play": "Playing.", "pause": "Paused.", "next": "Next song.", "previous": "Previous song."}
    return Outcome(words[op], f"spotify {op}")


def run(args: Args, web=None) -> Outcome:
    """`web`: a Spotify Web API client, or None. Local MPRIS is tried first (no network)."""
    op = str(args["op"])
    status = _status()
    if status in (BLOCKED, NO_ANSWER) or status is None:
        if web is not None:
            return _run_web(op, web)
        if status == NO_ANSWER:
            return Outcome("Spotify is running but isn't answering me.", ok=False,
                           cause="Spotify is on the system but didn't respond to the control request")
        if status == BLOCKED:
            return Outcome("Spotify's sandbox won't let me control it.", ok=False,
                           cause="the Spotify snap blocks other programs from controlling it. Set up "
                                 "Spotify song search (a client ID) and I'll control it online instead, "
                                 "or use the deb or flatpak version")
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


def make_action(web_factory: Callable[[], object | None] | None = None) -> Action:
    """`web_factory` returns a Web API client (only when you've set up Spotify login), else None."""
    return Action("spotify", Risk.SAFE, parse,
                  lambda args: run(args, web_factory() if web_factory else None), ready=running)


ACTION = make_action()
