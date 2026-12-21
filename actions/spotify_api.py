"""Spotify Web API client: tokens, search, and starting playback.

Opt-in and the only part of Bati's actions that uses the network. It needs your
own Spotify app's Client ID (BATI_SPOTIFY_CLIENT_ID) and a Premium account. Login
uses PKCE, so there is no client secret anywhere. Tokens are kept in
~/.config/bati/spotify.json (mode 0600) and never leave your machine except to
Spotify itself.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

AUTH_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
API = "https://api.spotify.com/v1"
SCOPES = "user-modify-playback-state user-read-playback-state"
REDIRECT_URI = "http://127.0.0.1:8888/callback"      # must be added in your Spotify app settings
TIMEOUT = 8
_EXPIRY_MARGIN = 60

# http(method, url, headers, body) -> (status, parsed json or {})
Http = Callable[[str, str, dict, bytes | None], tuple[int, dict]]


class SpotifyError(Exception):
    """Carries a sentence that is safe to speak."""


def token_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "bati" / "spotify.json"


def urllib_http(method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, dict]:
    req = urllib.request.Request(url, data=body, method=method,
                                 headers={"User-Agent": "Bati", **headers})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read() or b"{}")
        except ValueError:
            return exc.code, {}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise SpotifyError("I couldn't reach Spotify.") from exc


def save_tokens(tokens: dict, path: Path | None = None) -> None:
    path = path or token_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)     # private from the start
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(tokens, f)
    os.replace(tmp, path)


def exchange(form: dict, http: Http = urllib_http) -> dict:
    """POST to the token endpoint; returns tokens with an absolute expires_at."""
    body = urllib.parse.urlencode(form).encode()
    status, data = http("POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"}, body)
    if status != 200 or "access_token" not in data:
        raise SpotifyError("Spotify login has expired. Run the Spotify login again.")
    return {"access_token": data["access_token"], "refresh_token": data.get("refresh_token", ""),
            "expires_at": time.time() + int(data.get("expires_in", 3600))}


class SpotifyAPI:
    def __init__(self, client_id: str, http: Http = urllib_http, path: Path | None = None,
                 clock: Callable[[], float] = time.time) -> None:
        self.client_id = client_id
        self._http = http
        self._path = path or token_path()
        self._clock = clock

    # -- tokens -------------------------------------------------------------------
    def _load(self) -> dict:
        try:
            tokens = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise SpotifyError("Spotify isn't set up yet. Run the Spotify login once.") from None
        if not isinstance(tokens, dict) or "access_token" not in tokens:
            raise SpotifyError("Spotify isn't set up yet. Run the Spotify login once.")
        return tokens

    def _token(self) -> str:
        tokens = self._load()
        if tokens.get("expires_at", 0) - self._clock() > _EXPIRY_MARGIN:
            return str(tokens["access_token"])
        if not tokens.get("refresh_token"):
            raise SpotifyError("Spotify login has expired. Run the Spotify login again.")
        fresh = exchange({"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"],
                          "client_id": self.client_id}, self._http)
        fresh["refresh_token"] = fresh["refresh_token"] or tokens["refresh_token"]
        save_tokens(fresh, self._path)
        return str(fresh["access_token"])

    # -- requests -----------------------------------------------------------------------
    def _call(self, method: str, path: str, params: dict | None = None,
              payload: dict | None = None) -> tuple[int, dict]:
        url = API + path + (f"?{urllib.parse.urlencode(params)}" if params else "")
        headers = {"Authorization": f"Bearer {self._token()}"}
        body = None
        if payload is not None:
            body, headers["Content-Type"] = json.dumps(payload).encode(), "application/json"
        status, data = self._http(method, url, headers, body)
        if status == 401:
            raise SpotifyError("Spotify login has expired. Run the Spotify login again.")
        if status == 429:
            raise SpotifyError("Spotify says to slow down. Try again in a moment.")
        return status, data

    def search(self, query: str, kinds: str = "track,artist,album,playlist") -> dict:
        status, data = self._call("GET", "/search", {"q": query[:100], "type": kinds, "limit": 5})
        if status != 200:
            raise SpotifyError("Spotify search didn't work.")
        return data

    def device_id(self) -> str | None:
        """The active device, else this computer, else any device that accepts commands."""
        status, data = self._call("GET", "/me/player/devices")
        devices = [d for d in data.get("devices", []) if not d.get("is_restricted")] if status == 200 else []
        for pick in (lambda d: d.get("is_active"), lambda d: d.get("type") == "Computer", lambda d: True):
            for d in devices:
                if pick(d) and d.get("id"):
                    return str(d["id"])
        return None

    def state(self) -> dict | None:
        """Current playback ({'is_playing', 'title', 'artists'}), or None when nothing is active."""
        status, data = self._call("GET", "/me/player")
        if status != 200 or not data:
            return None
        item = data.get("item") or {}
        artists = [a.get("name", "") for a in (item.get("artists") or []) if isinstance(a, dict)]
        return {"is_playing": bool(data.get("is_playing")), "title": str(item.get("name", ""))[:120],
                "artists": " and ".join(a for a in artists[:2] if a)[:120]}

    def is_playing(self) -> bool:
        state = self.state()
        return bool(state and state["is_playing"])

    _TRANSPORT = {"play": ("PUT", "/me/player/play"), "pause": ("PUT", "/me/player/pause"),
                  "next": ("POST", "/me/player/next"), "previous": ("POST", "/me/player/previous")}

    def transport(self, op: str) -> None:
        """Resume, pause, skip: the same keys as the media buttons, through Spotify's servers."""
        method, path = self._TRANSPORT[op]                 # only these four fixed requests exist
        device = self.device_id()
        if device is None:
            raise SpotifyError("I can't find Spotify running. Open Spotify first.")
        status, _ = self._call(method, path, {"device_id": device})
        if status == 403:
            raise SpotifyError("Spotify Premium is needed to control playback from here.")
        if status == 404:
            raise SpotifyError("I can't find Spotify running. Open Spotify first.")
        if status not in (200, 202, 204):
            raise SpotifyError("Spotify wouldn't do that.")

    def play(self, uri: str) -> None:
        """Start a track URI, or an album/artist/playlist context, on a device."""
        device = self.device_id()
        if device is None:
            raise SpotifyError("I can't find Spotify running. Open Spotify first.")
        payload = {"uris": [uri]} if uri.startswith("spotify:track:") else {"context_uri": uri}
        status, _ = self._call("PUT", "/me/player/play", {"device_id": device}, payload)
        if status == 403:
            raise SpotifyError("Spotify Premium is needed to play songs from here.")
        if status == 404:
            raise SpotifyError("I can't find Spotify running. Open Spotify first.")
        if status not in (200, 202, 204):
            raise SpotifyError("Spotify wouldn't start that.")
