"""One-time Spotify login:  .venv/bin/python -m actions.spotify_auth

1. Create an app at https://developer.spotify.com/dashboard
2. Add this Redirect URI to it:  http://127.0.0.1:8888/callback
3. Put its Client ID in ~/.config/bati/bati.env as BATI_SPOTIFY_CLIENT_ID=...
4. Run this command, approve in the browser. Tokens are saved privately.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import secrets
import sys
import urllib.parse
import webbrowser

import config
from actions import spotify_api as api


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def authorize_url(client_id: str, challenge: str, state: str) -> str:
    return api.AUTH_URL + "?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": client_id, "scope": api.SCOPES,
        "redirect_uri": api.REDIRECT_URI, "code_challenge_method": "S256",
        "code_challenge": challenge, "state": state})


def wait_for_code(state: str, timeout: float = 180.0) -> str:
    """Listen on 127.0.0.1 only for the one redirect from Spotify."""
    result: dict[str, str] = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:                                    # noqa: N802
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            ok = query.get("state", [""])[0] == state and "code" in query
            if ok:
                result["code"] = query["code"][0]
            self.send_response(200 if ok else 400)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"Bati is connected to Spotify. You can close this tab." if ok
                             else b"Login failed. Please try again.")

        def log_message(self, *args) -> None:                        # keep the code out of logs
            pass

    server = http.server.HTTPServer(("127.0.0.1", 8888), Handler)
    server.timeout = timeout
    try:
        server.handle_request()
    finally:
        server.server_close()
    if "code" not in result:
        raise api.SpotifyError("No valid response from Spotify.")
    return result["code"]


def main() -> int:
    client_id = config.SPOTIFY_CLIENT_ID
    if not client_id:
        print("Set BATI_SPOTIFY_CLIENT_ID first (see the top of this file).", file=sys.stderr)
        return 1
    verifier, challenge = pkce_pair()
    state = secrets.token_urlsafe(16)
    url = authorize_url(client_id, challenge, state)
    print("Opening your browser to approve Bati. If it doesn't open, visit:\n" + url)
    webbrowser.open(url)
    try:
        code = wait_for_code(state)
        tokens = api.exchange({"grant_type": "authorization_code", "code": code,
                               "redirect_uri": api.REDIRECT_URI, "client_id": client_id,
                               "code_verifier": verifier})
    except api.SpotifyError as exc:
        print(f"Failed: {exc}", file=sys.stderr)
        return 1
    api.save_tokens(tokens)
    print(f"Done. Saved to {api.token_path()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
