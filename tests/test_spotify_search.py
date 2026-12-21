"""Spotify song search: parsing, token handling, search choice and playback calls."""
import base64
import hashlib
import json
import os
import stat

import pytest

from actions import spotify_api as api
from actions import spotify_auth, spotify_search as ss
from actions.router import ActionRouter

TRACK = "spotify:track:" + "a" * 22
ALBUM = "spotify:album:" + "b" * 22
ARTIST = "spotify:artist:" + "c" * 22
LIST = "spotify:playlist:" + "d" * 22


@pytest.mark.parametrize("text,expect", [
    ("play Bohemian Rhapsody by Queen", {"query": "bohemian rhapsody queen", "kind": "auto"}),
    ("Play the album Thriller on Spotify.", {"query": "thriller", "kind": "album"}),
    ("play the song Blinding Lights", {"query": "blinding lights", "kind": "track"}),
    ("play some Taylor Swift", {"query": "taylor swift", "kind": "artist"}),
    ("play my workout playlist", {"query": "workout", "kind": "playlist"}),
    ("please play don't stop believin' for me", {"query": "don't stop believin'", "kind": "auto"}),
])
def test_search_phrases(text, expect):
    assert ss.parse(text) == expect


@pytest.mark.parametrize("text", ["play", "play music", "play something", "play it again", "play the next song",
                                  "play chess", "play 123", "open spotify", "what's playing",
                                  "play " + "x" * 100, "I want to play"])
def test_not_searches(text):
    assert ss.parse(text) is None


def test_odd_characters_never_reach_the_query():
    assert ss.parse("play hello; rm -rf / $(reboot)")["query"] == "hello rm rf reboot"


# ---- choosing a result ---------------------------------------------------------------------
DATA = {"tracks": {"items": [{"name": "Bohemian Rhapsody", "uri": TRACK, "artists": [{"name": "Queen"}]}]},
        "artists": {"items": [{"name": "Queen", "uri": ARTIST}]},
        "albums": {"items": [{"name": "Thriller", "uri": ALBUM, "artists": [{"name": "Michael Jackson"}]}]},
        "playlists": {"items": [None, {"name": "Workout Mix", "uri": LIST}]}}


def test_pick_prefers_an_exact_artist_then_the_track():
    assert ss.pick(DATA, "queen", "auto") == (ARTIST, "Playing Queen.")
    assert ss.pick(DATA, "bohemian rhapsody queen", "auto") == (TRACK, "Playing Bohemian Rhapsody by Queen.")
    assert ss.pick(DATA, "thriller", "album") == (ALBUM, "Playing the album Thriller by Michael Jackson.")
    assert ss.pick(DATA, "workout", "playlist") == (LIST, "Playing the playlist Workout Mix.")   # null entries skipped
    assert ss.pick({"tracks": {"items": []}}, "x", "auto") is None


def test_malformed_uris_are_never_played():
    bad = {"tracks": {"items": [{"name": "x", "uri": "spotify:track:../../etc", "artists": []},
                                {"name": "y", "uri": "https://evil.example/x", "artists": []}]}}
    assert ss.pick(bad, "x", "auto") is None


# ---- API client (fake HTTP) ---------------------------------------------------------------
class FakeHttp:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, headers, body))
        for (m, frag), reply in self.routes.items():
            if m == method and frag in url:
                return reply(body) if callable(reply) else reply
        return 404, {}


def tokens(tmp_path, expires=10_000.0, refresh="r1"):
    p = tmp_path / "spotify.json"
    api.save_tokens({"access_token": "A1", "refresh_token": refresh, "expires_at": expires}, p)
    return p


def test_tokens_are_saved_private(tmp_path):
    p = tokens(tmp_path)
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o600


def test_expired_token_is_refreshed_and_saved(tmp_path):
    p = tokens(tmp_path, expires=100.0)
    http = FakeHttp({("POST", "api/token"): (200, {"access_token": "A2", "expires_in": 3600}),
                     ("GET", "/search"): (200, DATA)})
    client = api.SpotifyAPI("cid", http, p, clock=lambda: 1000.0)
    client.search("queen")
    refresh = next(c for c in http.calls if "api/token" in c[1])
    assert b"grant_type=refresh_token" in refresh[3] and b"client_id=cid" in refresh[3]
    assert http.calls[-1][2]["Authorization"] == "Bearer A2"
    saved = json.loads(p.read_text())
    assert saved["refresh_token"] == "r1" and saved["access_token"] == "A2"      # old refresh token kept
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o600


def test_missing_or_rejected_login_gives_a_speakable_error(tmp_path):
    with pytest.raises(api.SpotifyError, match="isn't set up"):
        api.SpotifyAPI("cid", FakeHttp({}), tmp_path / "none.json").search("x")
    http = FakeHttp({("GET", "/search"): (401, {})})
    with pytest.raises(api.SpotifyError, match="login has expired"):
        api.SpotifyAPI("cid", http, tokens(tmp_path), clock=lambda: 0.0).search("x")


def devices(*ds):
    return {("GET", "/me/player/devices"): (200, {"devices": list(ds)})}


def test_play_uses_the_active_device_and_right_payload(tmp_path):
    played = {}
    http = FakeHttp({**devices({"id": "pc", "type": "Computer", "is_active": False},
                               {"id": "phone", "type": "Smartphone", "is_active": True}),
                     ("PUT", "/me/player/play"): lambda b: (played.update(body=json.loads(b)) or (204, {}))})
    client = api.SpotifyAPI("cid", http, tokens(tmp_path), clock=lambda: 0.0)
    client.play(TRACK)
    assert played["body"] == {"uris": [TRACK]} and "device_id=phone" in http.calls[-1][1]
    client.play(ALBUM)
    assert played["body"] == {"context_uri": ALBUM}


def test_play_falls_back_to_this_computer_and_reports_problems(tmp_path):
    http = FakeHttp({**devices({"id": "tv", "type": "TV", "is_active": False},
                               {"id": "pc", "type": "Computer", "is_active": False},
                               {"id": "locked", "type": "Computer", "is_active": True, "is_restricted": True}),
                     ("PUT", "/me/player/play"): (204, {})})
    api.SpotifyAPI("cid", http, tokens(tmp_path), clock=lambda: 0.0).play(TRACK)
    assert "device_id=pc" in http.calls[-1][1]
    none = FakeHttp(devices())
    with pytest.raises(api.SpotifyError, match="Open Spotify"):
        api.SpotifyAPI("cid", none, tokens(tmp_path), clock=lambda: 0.0).play(TRACK)
    premium = FakeHttp({**devices({"id": "pc", "type": "Computer", "is_active": True}),
                        ("PUT", "/me/player/play"): (403, {})})
    with pytest.raises(api.SpotifyError, match="Premium"):
        api.SpotifyAPI("cid", premium, tokens(tmp_path), clock=lambda: 0.0).play(TRACK)


# ---- the voice action end to end ---------------------------------------------------------------------
class FakeAPI:
    def __init__(self, data=DATA, error=None, plays=True):
        self.data, self.error, self.played, self.queries, self.plays = data, error, [], [], plays

    def is_playing(self):
        return self.plays and bool(self.played)

    def search(self, q):
        self.queries.append(q)
        if self.error:
            raise self.error
        return self.data

    def play(self, uri):
        self.played.append(uri)


def test_voice_search_plays_the_best_match():
    fake = FakeAPI()
    router = ActionRouter([ss.make_action("cid", lambda cid: fake, sleep=lambda s: None)])
    assert router.handle("play Bohemian Rhapsody by Queen") == "Playing Bohemian Rhapsody by Queen."
    assert fake.played == [TRACK] and fake.queries == ["bohemian rhapsody queen"]
    assert router.handle("tell me a joke") is None


def test_voice_search_failures_are_spoken_not_raised():
    r = lambda api_: ActionRouter([ss.make_action("cid", lambda cid: api_, sleep=lambda s: None)]).handle("play Queen")
    assert r(FakeAPI(data={})) == "I couldn't find queen on Spotify."
    assert r(FakeAPI(error=api.SpotifyError("Spotify Premium is needed to play songs from here."))) \
        == "Spotify Premium is needed to play songs from here."


def test_search_is_only_registered_when_a_client_id_is_set(monkeypatch):
    import config
    from actions.builtin import build_router
    from actions.timers import TimerService
    monkeypatch.setattr(config, "SPOTIFY_CLIENT_ID", "")
    assert "spotify.search" not in build_router(TimerService()).names
    monkeypatch.setattr(config, "SPOTIFY_CLIENT_ID", "cid")
    assert "spotify.search" in build_router(TimerService()).names


# ---- login helpers ---------------------------------------------------------------------------------------
def test_pkce_challenge_matches_the_verifier_and_url_has_no_secret():
    verifier, challenge = spotify_auth.pkce_pair()
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert challenge == expected and len(verifier) >= 43
    url = spotify_auth.authorize_url("cid", challenge, "st")
    assert "code_challenge_method=S256" in url and "client_id=cid" in url and "secret" not in url
    assert "127.0.0.1%3A8888%2Fcallback" in url


def test_search_checks_that_music_really_started():
    from actions.router import ActionRouter
    quiet = FakeAPI(plays=False)
    router = ActionRouter([ss.make_action("cid", lambda cid: quiet, sleep=lambda s: None)])
    assert router.handle("play Queen") == "Spotify took the request, but nothing started playing."
    rec = router.history[-1]
    assert rec.name == "spotify.search" and not rec.ok and "reports nothing playing" in rec.cause


# ---- transport through the Web API (for a sandboxed/snap Spotify) -----------------------------------
from actions import runner, spotify

DENIED = runner.Result(False, "", "GDBus.Error:org.freedesktop.DBus.Error.AccessDenied: An AppArmor policy prevents")
PC = {"id": "pc", "type": "Computer", "is_active": True}


def web_client(tmp_path, routes):
    http = FakeHttp({**devices(PC), **routes})
    return api.SpotifyAPI("cid", http, tokens(tmp_path), clock=lambda: 0.0), http


@pytest.mark.parametrize("op,method,path", [("pause", "PUT", "/me/player/pause"), ("play", "PUT", "/me/player/play"),
                                            ("next", "POST", "/me/player/next"), ("previous", "POST", "/me/player/previous")])
def test_transport_sends_the_fixed_request_to_the_right_device(tmp_path, op, method, path):
    client, http = web_client(tmp_path, {(method, path): (204, {})})
    client.transport(op)
    m, url, _, body = http.calls[-1]
    assert m == method and url.endswith(f"{path}?device_id=pc") and body is None


def test_transport_errors_are_speakable(tmp_path):
    client, _ = web_client(tmp_path, {("PUT", "/me/player/pause"): (403, {})})
    with pytest.raises(api.SpotifyError, match="Premium"):
        client.transport("pause")
    nodev = api.SpotifyAPI("cid", FakeHttp(devices()), tokens(tmp_path), clock=lambda: 0.0)
    with pytest.raises(api.SpotifyError, match="Open Spotify"):
        nodev.transport("next")
    with pytest.raises(KeyError):
        client.transport("shutdown")                          # only the four fixed requests exist


def test_state_reads_title_artists_and_playing(tmp_path):
    body = {"is_playing": True, "item": {"name": "Hello", "artists": [{"name": "Adele"}, {"name": "X"}, {"name": "Y"}]}}
    client, _ = web_client(tmp_path, {("GET", "/me/player"): (200, body)})
    assert client.state() == {"is_playing": True, "title": "Hello", "artists": "Adele and X"}
    idle, _ = web_client(tmp_path, {("GET", "/me/player"): (204, {})})
    assert idle.state() is None and idle.is_playing() is False


class FakeWeb:
    def __init__(self, playing=False, fail=None, nothing=False):
        self.playing, self.fail, self.nothing, self.sent = playing, fail, nothing, []

    def transport(self, op):
        if self.fail:
            raise self.fail
        self.sent.append(op)
        if op == "pause":
            self.playing = False
        if op == "play":
            self.playing = True

    def state(self):
        return None if self.nothing else {"is_playing": self.playing, "title": "Hello", "artists": "Adele"}


@pytest.fixture
def no_wait(monkeypatch):
    monkeypatch.setattr(spotify, "sleep", lambda s: None)


def test_blocked_spotify_is_controlled_through_the_web_api(monkeypatch, no_wait):
    monkeypatch.setattr(spotify.runner, "run", lambda argv, timeout=5.0: DENIED)
    web = FakeWeb(playing=True)
    assert spotify.run({"op": "pause"}, web).spoken == "Paused." and web.sent == ["pause"]
    assert spotify.run({"op": "play"}, web).spoken == "Playing."
    assert spotify.run({"op": "next"}, web).spoken == "Next song."
    assert spotify.run({"op": "now"}, web).spoken == "This is Hello by Adele."
    web.playing = False
    assert spotify.run({"op": "now"}, web).spoken == "Spotify is paused."
    assert spotify.run({"op": "now"}, FakeWeb(nothing=True)).spoken == "Nothing is playing right now."


def test_web_route_reads_back_and_reports_what_really_happened(monkeypatch, no_wait):
    monkeypatch.setattr(spotify.runner, "run", lambda argv, timeout=5.0: DENIED)

    class Stuck(FakeWeb):
        def transport(self, op): self.sent.append(op)           # accepted, but nothing changes

    out = spotify.run({"op": "pause"}, Stuck(playing=True))
    assert not out.ok and "didn't pause" in out.spoken and "state didn't change" in out.cause
    out = spotify.run({"op": "play"}, FakeWeb(fail=api.SpotifyError("Spotify Premium is needed to control playback from here.")))
    assert not out.ok and "Premium" in out.spoken


def test_local_control_is_preferred_and_web_is_only_a_fallback(monkeypatch, no_wait):
    state = {"s": "Playing"}

    def fake(argv, timeout=5.0):
        if "Properties.Get" in " ".join(argv):
            return runner.Result(True, f"(<'{state['s']}'>,)")
        if argv[-1].endswith(".Pause"):
            state["s"] = "Paused"
        return runner.Result(True, "()")

    monkeypatch.setattr(spotify.runner, "run", fake)
    web = FakeWeb()
    assert spotify.run({"op": "pause"}, web).spoken == "Paused." and web.sent == []      # never touched the network
    monkeypatch.setattr(spotify.runner, "run", lambda argv, timeout=5.0: runner.Result(False, "", "no such name"))
    assert spotify.run({"op": "pause"}, FakeWeb(playing=True)).spoken == "Paused."        # not running here: web


def test_blocked_without_a_client_id_tells_you_how_to_fix_it(monkeypatch):
    monkeypatch.setattr(spotify.runner, "run", lambda argv, timeout=5.0: DENIED)
    out = spotify.run({"op": "pause"})
    assert not out.ok and "client ID" in out.cause


def test_web_client_is_wired_only_when_a_client_id_is_set(monkeypatch):
    import config
    from actions.builtin import build_router
    from actions.timers import TimerService
    seen = []
    monkeypatch.setattr(spotify, "run", lambda args, web=None: seen.append(web) or spotify.Outcome("x"))
    for cid, expect_web in (("", False), ("abc", True)):
        monkeypatch.setattr(config, "SPOTIFY_CLIENT_ID", cid)
        build_router(TimerService()).handle("pause the music")
        assert (seen[-1] is not None) is expect_web


# ---- no Spotify login: "play X" opens a search instead of failing (regression: the LLM made excuses) ----
def test_without_login_play_opens_a_spotify_search_and_says_exactly_that():
    sent = []
    act = ss.make_fallback(launch=lambda argv: sent.append(argv) or True, wait=lambda i: True, has_opener=lambda: True)
    args = act.parse("Play Blood Twist by Bruno Mars")
    out = act.run(args)
    assert sent == [["xdg-open", "spotify:search:blood%20twist%20bruno%20mars"]]
    assert out.ok and "opened a Spotify search for blood twist bruno mars" in out.spoken and "Press play" in out.spoken


def test_fallback_never_puts_odd_characters_in_the_link_and_reports_failures():
    sent = []
    act = ss.make_fallback(launch=lambda argv: sent.append(argv) or True, wait=lambda i: True, has_opener=lambda: True)
    act.run(act.parse("play hello; rm -rf / $(reboot) don't stop"))
    assert sent[0] == ["xdg-open", "spotify:search:hello%20rm%20rf%20reboot%20don%27t%20stop"]
    bad = ss.make_fallback(launch=lambda a: True, wait=lambda i: False, has_opener=lambda: True).run({"query": "x y", "kind": "auto"})
    assert not bad.ok and "don't see it running" in bad.spoken
    nope = ss.make_fallback(launch=lambda a: False, wait=lambda i: True, has_opener=lambda: True).run({"query": "x y", "kind": "auto"})
    assert not nope.ok and "couldn't open" in nope.spoken
    assert not ss.make_fallback(has_opener=lambda: False).run({"query": "x y", "kind": "auto"}).ok


def test_play_requests_never_fall_through_to_the_llm(monkeypatch):
    import config
    from actions.builtin import build_router
    from actions.timers import TimerService
    monkeypatch.setattr(config, "SPOTIFY_CLIENT_ID", "")
    router = build_router(TimerService())
    assert "spotify.open_search" in router.names and "spotify.search" not in router.names
    assert router.names.index("spotify") < router.names.index("spotify.open_search")   # transport first
    assert router.handle("play the current song") is not None       # transport, not a search for "current song"
    assert router.history[-1].name == "spotify"
