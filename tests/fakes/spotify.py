"""A fake of Spotify's Web API and sign-in (BD5b), behind an httpx transport.

    fake_spotify.premium = False                    # a free account
    fake_spotify.add_device("Kitchen speaker")      # an open Spotify app
    fake_spotify.add("playlist", "Lofi Beats")      # something to find
    fake_spotify.add_mine("Focus")                  # one of their own playlists
    fake_spotify.add_liked("Song 1")                # one of their liked songs
    fake_spotify.library_scope = False              # a link made before liked songs
    state, code = fake_spotify.approve(authorize_url)  # they say yes
    fake_spotify.revoke()                           # every token stops working
    fake_spotify.play_songs(("Cardigan", 239), ("Willow", 214), at=120)  # MU1: a player
    fake_spotify.seek_to(30); fake_spotify.skip(); fake_spotify.pause_here()
    fake_spotify.resume(); fake_spotify.down = 3     # Spotify not answering 3 times

The MU1 player moves with the frozen clock: a song that runs out goes on to the next one
in `play_songs`, and after the last one nothing is playing. `GET /me/player` reads it;
`PUT /me/player/pause`, `PUT /me/player/seek` and `POST /me/player/next` change it, and
`pauses` and `seeks` keep when each happened (the clock) and on which song.

PKCE is checked: the token request's verifier must hash to the authorize URL's challenge.
Play without Premium answers 403 PREMIUM_REQUIRED; with no device, 404 NO_ACTIVE_DEVICE.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from themi import clock
from themi_home.connectors.spotify import SCOPES, SpotifyClient, SpotifyConfig

ACCOUNTS_URL = "https://accounts.spotify.test"
API_URL = "https://api.spotify.test/v1"
CLIENT_ID = "themi-spotify"
ACCESS_LIFETIME = timedelta(hours=1)


class FakeSpotify:
    def __init__(self) -> None:
        self.premium = True
        self.display_name = "Erin S"
        self.devices: list[dict] = []
        self.catalogue: list[dict] = []
        self.mine: list[dict] = []
        self.liked: list[dict] = []
        self.library_scope = True  # the link covers user-library-read
        self.codes: dict[str, tuple[str, str]] = {}  # code -> (redirect_uri, challenge)
        self.access: dict[str, datetime] = {}
        self.refresh_tokens: set[str] = set()
        self.playing: dict | None = None  # {"context_uri"|"uris", "device_id"}
        self.paused = False
        self.shuffle = False  # Spotify's own shuffle state
        self.calls: list[str] = []
        # MU1: the player
        self.songs: list[dict] = []  # {"uri", "name", "duration_ms"}
        self.song = 0  # the one playing, an index into songs
        self.song_start: datetime | None = None  # when its progress was 0 (while playing)
        self.held_ms = 0  # its progress while paused
        self.pauses: list[tuple[datetime, str]] = []
        self.seeks: list[tuple[datetime, str, int]] = []
        self.down = 0  # GET /me/player answers 503 this many more times
        self.transport = httpx.MockTransport(self._handle)

    def client(self) -> SpotifyClient:
        return SpotifyClient(
            SpotifyConfig(CLIENT_ID, ACCOUNTS_URL, API_URL), transport=self.transport
        )

    # ----- the test's controls ----------------------------------------------------------

    def add_device(self, name: str, *, active: bool = False, kind: str = "Speaker") -> str:
        device_id = f"dev-{len(self.devices) + 1}"
        self.devices.append({"id": device_id, "name": name, "is_active": active,
                             "is_restricted": False, "type": kind})  # fmt: skip
        return device_id

    def _entry(self, kind: str, name: str) -> dict:
        key = name.lower().replace(" ", "")
        return {"uri": f"spotify:{kind}:{key}", "name": name, "type": kind,
                "external_urls": {"spotify": f"https://open.spotify.com/{kind}/{key}"}}  # fmt: skip

    def add(self, kind: str, name: str) -> dict:
        entry = self._entry(kind, name)
        self.catalogue.append(entry)
        return entry

    def add_mine(self, name: str, tracks: int = 20) -> dict:
        entry = {**self._entry("playlist", name), "tracks": {"total": tracks}}
        self.mine.append(entry)
        return entry

    def add_liked(self, name: str) -> dict:
        entry = self._entry("track", name)
        self.liked.append(entry)
        return entry

    # ----- MU1: the player ------------------------------------------------------------

    def play_songs(self, *songs: tuple[str, float], at: float = 0) -> None:
        """Play these songs (name, seconds long) in turn, `at` seconds into the first."""
        self.songs = [
            {"uri": f"spotify:track:{name.lower().replace(' ', '')}", "name": name,
             "duration_ms": int(seconds * 1000)}
            for name, seconds in songs
        ]  # fmt: skip
        self.song = 0
        self.song_start = clock.now() - timedelta(seconds=at)
        self.paused = False
        if self.playing is None:
            self.playing = {"uris": [s["uri"] for s in self.songs], "device_id": "dev-1"}

    def _roll(self) -> dict | None:
        """The song now, after any that ran out while playing; None after the last."""
        while self.song < len(self.songs):
            current = self.songs[self.song]
            if self.paused or self.song_start is None:
                return current
            ends = self.song_start + timedelta(milliseconds=current["duration_ms"])
            if clock.now() < ends:
                return current
            self.song += 1
            self.song_start = ends
        self.song_start = None
        return None

    def progress_ms(self) -> int:
        if self.paused or self.song_start is None:
            return self.held_ms
        return int((clock.now() - self.song_start).total_seconds() * 1000)

    def now_playing(self) -> str | None:
        current = self._roll()
        return current["name"] if current else None

    def seek_to(self, seconds: float) -> None:
        self._roll()
        self.held_ms = int(seconds * 1000)
        if not self.paused:
            self.song_start = clock.now() - timedelta(seconds=seconds)

    def skip(self) -> None:
        self._roll()
        self.song += 1
        self.held_ms = 0
        self.song_start = None if self.paused else clock.now()

    def pause_here(self) -> None:
        self._roll()
        self.held_ms = self.progress_ms()
        self.paused = True

    def resume(self) -> None:
        self._roll()
        self.paused = False
        self.song_start = clock.now() - timedelta(milliseconds=self.held_ms)

    def _player(self) -> httpx.Response:
        if self.down > 0:
            self.down -= 1
            return httpx.Response(503, json={"error": {"status": 503, "message": "down"}})
        current = self._roll()
        if current is None:
            return httpx.Response(204)
        device = next((d for d in self.devices if d["is_active"]), None) or (
            self.devices[0] if self.devices else {"name": "Phone"}
        )
        return httpx.Response(200, json={
            "is_playing": not self.paused,
            "progress_ms": self.progress_ms(),
            "item": {"uri": current["uri"], "name": current["name"],
                     "duration_ms": current["duration_ms"]},
            "device": {"name": device["name"]},
        })  # fmt: skip

    def revoke(self) -> None:
        self.access.clear()
        self.refresh_tokens.clear()

    def approve(self, authorize_url: str) -> tuple[str, str]:
        query = parse_qs(urlparse(authorize_url).query)
        assert query["client_id"] == [CLIENT_ID]
        assert query["code_challenge_method"] == ["S256"]
        assert query["scope"] == [" ".join(SCOPES)]
        code = secrets.token_urlsafe(8)
        self.codes[code] = (query["redirect_uri"][0], query["code_challenge"][0])
        return query["state"][0], code

    # ----- the wire ---------------------------------------------------------------------

    def _handle(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        self.calls.append(f"{request.method} {url.path}")
        if url.host == urlparse(ACCOUNTS_URL).hostname:
            if url.path == "/api/token":
                return self._token(parse_qs(request.content.decode()))
            return httpx.Response(404)
        token = request.headers.get("Authorization", "").removeprefix("Bearer ")
        expires = self.access.get(token)
        if expires is None or clock.now() >= expires:
            return httpx.Response(401, json={"error": {"status": 401, "message": "expired"}})
        path = url.path.removeprefix("/v1")
        if path == "/me":
            product = "premium" if self.premium else "free"
            return httpx.Response(200, json={"product": product, "display_name": self.display_name})
        if path == "/me/playlists":
            return httpx.Response(200, json={"items": self.mine})
        if path == "/me/tracks":
            if not self.library_scope:
                return httpx.Response(
                    403, json={"error": {"status": 403, "message": "Insufficient client scope"}}
                )
            limit, offset = int(url.params.get("limit", 20)), int(url.params.get("offset", 0))
            page = [{"track": t} for t in self.liked[offset : offset + limit]]
            return httpx.Response(200, json={"items": page, "total": len(self.liked)})
        if path == "/search":
            words = url.params.get("q", "").lower().split()
            found: dict[str, dict] = {}
            for kind in ("playlist", "album", "track"):
                items = [e for e in self.catalogue if e["type"] == kind
                         and all(w in e["name"].lower() for w in words)]  # fmt: skip
                found[f"{kind}s"] = {"items": items[:3]}
            return httpx.Response(200, json=found)
        if path == "/me/player/devices":
            return httpx.Response(200, json={"devices": self.devices})
        if path == "/me/player/play":
            if not self.premium:
                return httpx.Response(403, json={"error": {"reason": "PREMIUM_REQUIRED"}})
            device = url.params.get("device_id")
            if not any(d["id"] == device for d in self.devices):
                return httpx.Response(404, json={"error": {"reason": "NO_ACTIVE_DEVICE"}})
            self.playing = {**json.loads(request.content or b"{}"), "device_id": device}
            self.paused = False
            return httpx.Response(204)
        if path == "/me/player/shuffle":
            if self.playing is None:
                return httpx.Response(404, json={"error": {"reason": "NO_ACTIVE_DEVICE"}})
            self.shuffle = url.params.get("state") == "true"
            return httpx.Response(204)
        if path == "/me/player" and request.method == "GET":
            return self._player()
        if path in ("/me/player/seek", "/me/player/next") and not self.premium:
            return httpx.Response(403, json={"error": {"reason": "PREMIUM_REQUIRED"}})
        if path == "/me/player/seek":
            now = self.now_playing()
            if now is None:
                return httpx.Response(404, json={"error": {"reason": "NO_ACTIVE_DEVICE"}})
            position = int(url.params.get("position_ms", 0))
            self.seek_to(position / 1000)
            self.seeks.append((clock.now(), now, position))
            return httpx.Response(204)
        if path == "/me/player/next":
            if self.now_playing() is None:
                return httpx.Response(404, json={"error": {"reason": "NO_ACTIVE_DEVICE"}})
            self.skip()
            return httpx.Response(204)
        if path == "/me/player/pause":
            if not self.premium:
                return httpx.Response(403, json={"error": {"reason": "PREMIUM_REQUIRED"}})
            if self.playing is None:
                return httpx.Response(404, json={"error": {"reason": "NO_ACTIVE_DEVICE"}})
            if self.songs:
                now = self.now_playing()
                self.pause_here()
                self.pauses.append((clock.now(), now or ""))
            self.paused = True
            return httpx.Response(204)
        return httpx.Response(404)

    def _token(self, form: dict[str, list[str]]) -> httpx.Response:
        def one(name: str) -> str:
            return form.get(name, [""])[0]

        if one("client_id") != CLIENT_ID:
            return httpx.Response(400, json={"error": "invalid_client"})
        grant = one("grant_type")
        if grant == "authorization_code":
            redirect, challenge = self.codes.pop(one("code"), ("", ""))
            digest = hashlib.sha256(one("code_verifier").encode()).digest()
            if redirect != one("redirect_uri") or challenge != (
                base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
            ):
                return httpx.Response(400, json={"error": "invalid_grant"})
        elif grant == "refresh_token":
            if one("refresh_token") not in self.refresh_tokens:
                return httpx.Response(400, json={"error": "invalid_grant"})
            self.refresh_tokens.discard(one("refresh_token"))
        else:
            return httpx.Response(400, json={"error": "unsupported_grant_type"})
        access, refresh = secrets.token_urlsafe(12), secrets.token_urlsafe(12)
        self.access[access] = clock.now() + ACCESS_LIFETIME
        self.refresh_tokens.add(refresh)
        return httpx.Response(200, json={"access_token": access, "refresh_token": refresh,
                                         "expires_in": 3600, "token_type": "Bearer"})  # fmt: skip


@pytest.fixture
def fake_spotify() -> FakeSpotify:
    return FakeSpotify()
