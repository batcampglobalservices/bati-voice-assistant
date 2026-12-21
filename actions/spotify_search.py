"""Voice: "play Bohemian Rhapsody by Queen", "play the album Thriller", "play Taylor Swift".

Searches Spotify and starts the best match on your own Spotify app (Premium).
Only runs when BATI_SPOTIFY_CLIENT_ID is set and you have logged in once.
What you say is sent to Spotify as the search text (that is the point); results are
only spoken, and only well-formed Spotify URIs are ever used to start playback.
"""
from __future__ import annotations

import re
import shutil
import time
import urllib.parse
from collections.abc import Callable

from actions import apps, runner, spotify
from actions.common import PREFIX, norm
from actions.spotify_api import SpotifyAPI, SpotifyError
from actions.types import Action, Args, Outcome, Risk

MAX_QUERY = 80
_URI = re.compile(r"^spotify:(track|album|artist|playlist):[A-Za-z0-9]{22}$")
_KINDS = {"song": "track", "track": "track", "album": "album", "playlist": "playlist",
          "artist": "artist", "some": "artist", "band": "artist"}
_PLAY = re.compile(PREFIX + r"play\s+(?:(?:the|a|an|my)\s+)?(?:(?P<kind>song|track|album|playlist|artist|band|some)\s+)?"
                   r"(?P<q>.+?)(?:\s+(?:on|in|with|using)\s+spotify)?(?:\s+for me)?$")
# things that are not a search ("play music" and friends belong to the transport controls)
_NOT_A_SEARCH = {"music", "spotify", "something", "anything", "song", "songs", "track", "tracks",
                 "something else", "it", "that", "this", "again", "playlist", "album", "artist",
                 "some music", "some songs", "me a song", "a song", "next", "previous", "last",
                 "the game", "a game", "chess", "football", "cards", "dead"}


def parse(text: str) -> Args | None:
    m = _PLAY.match(norm(text))
    if not m:
        return None
    query = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9' ]", " ", m.group("q").replace(" by ", " "))).strip()
    query = re.sub(r"^me ", "", query)                                       # "play me Hello"
    if re.match(r"(?:it|that|this|them|the same|something|anything)\b", query):
        return None                                                          # "play it again"
    kind = _KINDS.get(m.group("kind") or "", "auto")
    if kind == "auto" and (tail := re.search(r" (playlist|album)$", query)):
        kind, query = tail.group(1), query[:tail.start()].strip()         # "my workout playlist"
    if not (2 <= len(query) <= MAX_QUERY) or query in _NOT_A_SEARCH or not re.search(r"[a-z]", query):
        return None
    if re.match(r"(?:the )?(?:next|previous|last) (?:song|track|one)$", query):
        return None
    return {"query": query, "kind": kind}


def _items(data: dict, key: str) -> list[dict]:
    items = (data.get(key) or {}).get("items") or []
    return [i for i in items if isinstance(i, dict) and _URI.match(str(i.get("uri", "")))]


def pick(data: dict, query: str, kind: str) -> tuple[str, str] | None:
    """(uri, what to say) for the best result, or None."""
    tracks, albums = _items(data, "tracks"), _items(data, "albums")
    artists, playlists = _items(data, "artists"), _items(data, "playlists")

    def spoken(item: dict, noun: str = "") -> str:
        name = str(item.get("name", ""))[:100]
        by = (item.get("artists") or [{}])[0].get("name") if item.get("artists") else ""
        return f"Playing {noun}{name}" + (f" by {str(by)[:100]}." if by and noun != "the artist " else ".")

    order = {"track": ("track",), "album": ("album",), "playlist": ("playlist",), "artist": ("artist",),
             "auto": ("artist-exact", "track", "artist", "album", "playlist")}[kind]
    for want in order:
        if want == "artist-exact":
            for a in artists:
                if re.sub(r"[^a-z0-9 ]", "", str(a.get("name", "")).lower()).strip() == query:
                    return a["uri"], f"Playing {a['name'][:100]}."
        elif want == "track" and tracks:
            return tracks[0]["uri"], spoken(tracks[0])
        elif want == "artist" and artists:
            return artists[0]["uri"], f"Playing {str(artists[0].get('name', ''))[:100]}."
        elif want == "album" and albums:
            return albums[0]["uri"], spoken(albums[0], "the album ")
        elif want == "playlist" and playlists:
            return playlists[0]["uri"], spoken(playlists[0], "the playlist ")
    return None


def make_action(client_id: str, api_factory: Callable[[str], SpotifyAPI] = SpotifyAPI,
                sleep: Callable[[float], None] = time.sleep) -> Action:
    def run(args: Args) -> Outcome:
        query, kind = str(args["query"]), str(args["kind"])
        try:
            api = api_factory(client_id)
            found = pick(api.search(query), query, kind)
            if found is None:
                return Outcome(f"I couldn't find {query} on Spotify.", ok=False,
                               cause=f"Spotify's search for {query} returned nothing")
            uri, spoken = found
            api.play(uri)
            for _ in range(4):                                  # did it really start?
                sleep(1.0)
                if api.is_playing():
                    break
            else:
                return Outcome("Spotify took the request, but nothing started playing.", ok=False,
                               cause="Spotify accepted the play request but reports nothing playing")
        except SpotifyError as exc:
            return Outcome(str(exc), ok=False, cause=str(exc))
        return Outcome(spoken, f"spotify: {spoken.removeprefix('Playing ').rstrip('.')}")

    def ready() -> bool:
        """Spotify is up *and* has registered as a device we can play on."""
        try:
            return spotify.running() and api_factory(client_id).device_id() is not None
        except SpotifyError:
            return True        # not a startup problem: let run() report it

    return Action("spotify.search", Risk.SAFE, parse, run, ready=ready)


def make_fallback(launch=runner.launch, wait=apps.wait_for_app, has_opener=lambda: shutil.which("xdg-open") is not None) -> Action:
    """No Spotify login set up: "play X" opens Spotify's search for X instead of failing.

    It cannot press play for you, and it says so. Only a spotify:search: link made of the
    already-cleaned letters and digits of the query is ever passed to xdg-open.
    """
    def run(args: Args) -> Outcome:
        query = str(args["query"])
        if not has_opener():
            return Outcome("I can't open Spotify searches on this computer.", ok=False,
                           cause="xdg-open is not installed")
        uri = "spotify:search:" + urllib.parse.quote(query, safe="")
        if not launch(["xdg-open", uri]):
            return Outcome("I couldn't open Spotify.", ok=False, cause="the open command wouldn't start")
        if not wait("spotify"):
            return Outcome("I tried to open Spotify's search, but I don't see it running.", ok=False,
                           cause="no Spotify program appeared within 8 seconds")
        return Outcome(f"I opened a Spotify search for {query}. Press play on the top result.",
                       f"spotify search opened: {query}")

    return Action("spotify.open_search", Risk.SAFE, parse, run)
