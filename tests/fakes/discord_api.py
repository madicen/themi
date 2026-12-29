"""A local fake of Discord: its web API (the calls Themi makes), its Gateway, and files.

    async def test_a_dm(fake_discord, channel):
        await channel.dispatch("MESSAGE_CREATE", fake_discord.dm(ERIN, "hello"))
        assert fake_discord.texts(ERIN) == ["Hi Erin! ..."]

Events are made by `dm`, `tap`, `react`, `slash` and `said_in`, and handed to the channel or
sent over the Gateway with `push`. Like Discord it refuses text and labels that are too long, a
repeated one-time value gives the first message back, and a server's message that doesn't
mention Themi comes without its words. Refusals are queued per call with `fail`.
"""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from itertools import count
from typing import Any

import pytest
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response

from tests.fakes._server import BackgroundServer
from themi import clock

TOKEN = "fake-discord-token-for-the-local-test-server"
APP = "9000"
THEMI = "9001"
SERVER = "7000"
ERIN, HUSBAND, STRANGER = "1001", "1002", "1003"
HOME_CHANNEL, SECRET_CHANNEL = "5001", "5002"
SEE = 1 << 10


@dataclass
class Call:
    method: str
    path: str
    body: Any
    file: bytes | None = None
    ok: bool = True


@dataclass
class State:
    calls: list[Call] = field(default_factory=list)
    messages: dict[str, list[dict[str, Any]]] = field(default_factory=dict)  # by channel
    nonces: dict[str, dict[str, Any]] = field(default_factory=dict)
    files: dict[str, bytes] = field(default_factory=dict)
    gone: set[str] = field(default_factory=set)  # files whose address ran out
    failures: list[tuple[str, str, int, int, float]] = field(default_factory=list)
    lost: list[tuple[str, str]] = field(default_factory=list)  # done, but the answer never came
    servers: list[dict[str, Any]] = field(default_factory=lambda: [{"id": SERVER, "name": "Home"}])
    in_server: set[str] = field(default_factory=lambda: {ERIN, HUSBAND, THEMI})
    acknowledged: set[str] = field(default_factory=set)
    sign_ins: list[str] = field(default_factory=list)  # "identify" and "resume", in order
    log: list[dict[str, Any]] = field(default_factory=list)  # this session's events, for a resume
    beats: int = 0
    answers_beats: bool = True
    sign_ins_left: int = 1000
    invalid_next: list[bool] = field(default_factory=list)  # op 9 instead of a session
    close_next: list[int] = field(default_factory=list)  # a close code instead of a session


class FakeDiscord:
    def __init__(self, port: int = 0) -> None:
        self.state = State()
        self.heartbeat_ms = 40
        self._lock = threading.RLock()
        self._ids = count(100_000)
        self._socket: tuple[WebSocket, asyncio.AbstractEventLoop] | None = None
        self.app = FastAPI()
        self.app.add_api_websocket_route("/gateway/", self._gateway)
        self.app.add_api_route("/files/{file_id}", self._file, methods=["GET"])
        self.app.add_api_route(
            "/api/{path:path}", self._api, methods=["GET", "POST", "PUT", "PATCH", "DELETE"]
        )
        self._background = BackgroundServer(self.app, port)

    @property
    def base_url(self) -> str:
        return f"{self._background.url}/api"

    def start(self) -> None:
        self._background.start()

    def stop(self) -> None:
        self._background.stop()

    def reset(self) -> None:
        with self._lock:
            self.state = State()
            self._socket = None

    # ----- making what Discord would send -------------------------------------------------

    def next_id(self) -> str:
        return str(next(self._ids))

    @staticmethod
    def dm_channel(user: str) -> str:
        return f"3{user}"

    def _person(self, user: str) -> dict[str, Any]:
        return {"id": user, "username": f"user{user}", "bot": user == THEMI}

    def dm(
        self,
        user: str,
        text: str,
        *,
        files: list[dict[str, Any]] | None = None,
        reply_to: str | None = None,
        at: str | None = None,
    ) -> dict[str, Any]:
        """A direct message to Themi (kept, so it can be read again later)."""
        return self._written(self.dm_channel(user), user, text, files, reply_to, at)

    def said_in(
        self, channel: str, user: str, text: str, *, mentions: bool = False, **extra: Any
    ) -> dict[str, Any]:
        """A message in the server. Discord leaves the words out unless Themi is mentioned."""
        words = f"<@{THEMI}> {text}" if mentions else ""
        message = self._written(channel, user, words, None, None, None)
        message["mentions"] = [self._person(THEMI)] if mentions else []
        return message | {"guild_id": SERVER} | extra

    def _written(
        self,
        channel: str,
        user: str,
        text: str,
        files: list[dict[str, Any]] | None,
        reply_to: str | None,
        at: str | None,
    ) -> dict[str, Any]:
        message = {
            "id": self.next_id(),
            "channel_id": channel,
            "author": self._person(user),
            "content": text,
            "timestamp": at or clock.now().isoformat(),
            "type": 19 if reply_to else 0,
            "attachments": files or [],
            "mentions": [],
        }
        if reply_to:
            message["message_reference"] = {"message_id": reply_to, "channel_id": channel}
        with self._lock:
            self.state.messages.setdefault(channel, []).append(message)
        return message

    def add_file(self, data: bytes, kind: str, **extra: Any) -> dict[str, Any]:
        file_id = self.next_id()
        with self._lock:
            self.state.files[file_id] = data
        return {
            "id": file_id,
            "filename": "file",
            "content_type": kind,
            "size": len(data),
            "url": f"{self._background.url}/files/{file_id}",
            **extra,
        }

    def _interaction(
        self, kind: int, user: str, channel: str | None, data: dict[str, Any]
    ) -> dict[str, Any]:
        made = {
            "id": self.next_id(),
            "application_id": APP,
            "type": kind,
            "token": f"interaction-{self.next_id()}",
            "data": data,
            "channel_id": channel or self.dm_channel(user),
        }
        if channel is None:
            return made | {"user": self._person(user)}
        where = {"id": channel, "name": "home"}
        return made | {
            "guild_id": SERVER, "member": {"user": self._person(user)}, "channel": where,
        }  # fmt: skip

    def tap(
        self, user: str, custom_id: str, message: str, *, channel: str | None = None
    ) -> dict[str, Any]:
        made = self._interaction(3, user, channel, {"custom_id": custom_id, "component_type": 2})
        return made | {"message": {"id": message}}

    def slash(self, user: str, name: str, words: str = "", *, channel: str | None = None) -> dict:
        options = [{"name": "words", "type": 3, "value": words}] if words else []
        return self._interaction(2, user, channel, {"name": name, "options": options})

    def react(self, user: str, emoji: str, message: str, **extra: Any) -> dict[str, Any]:
        return {
            "user_id": user,
            "channel_id": self.dm_channel(user),
            "message_id": message,
            "emoji": {"id": None, "name": emoji},
            **extra,
        }

    # ----- trouble ------------------------------------------------------------------------

    def fail(
        self, method: str, ending: str, status: int, code: int = 0, *,
        times: int = 1, retry_after: float = 0,
    ) -> None:  # fmt: skip
        """The next `times` calls whose path ends so are refused."""
        with self._lock:
            self.state.failures += [(method, ending, status, code, retry_after)] * times

    def lose_answer(self, method: str, ending: str, times: int = 1) -> None:
        """Discord does it, but its answer is cut off."""
        with self._lock:
            self.state.lost += [(method, ending)] * times

    # ----- inspecting what Themi did --------------------------------------------------------

    def calls(self, method: str, ending: str = "") -> list[Call]:
        with self._lock:
            return [
                c for c in self.state.calls
                if c.method == method and c.path.endswith(ending) and c.ok
            ]  # fmt: skip

    def in_channel(self, channel: str) -> list[dict[str, Any]]:
        """Themi's messages there, as they are now."""
        with self._lock:
            return [m for m in self.state.messages.get(channel, []) if m["author"]["id"] == THEMI]

    def posts(self, user: str) -> list[dict[str, Any]]:
        return self.in_channel(self.dm_channel(user))

    def texts(self, user: str) -> list[str]:
        return [shown(m) for m in self.posts(user)]

    @staticmethod
    def buttons(message: dict[str, Any]) -> list[dict[str, Any]]:
        return [b for row in message.get("components") or [] for b in row["components"]]

    def button(self, user: str, label: str, *, channel: str | None = None) -> tuple[str, str]:
        """The latest button of that name: its message's id, and its hidden value."""
        for message in reversed(self.in_channel(channel or self.dm_channel(user))):
            for b in self.buttons(message):
                if b["label"] == label and "custom_id" in b:
                    return message["id"], b["custom_id"]
        raise AssertionError(f"no {label!r} button was sent")

    def answers(self, interaction: dict[str, Any]) -> list[Call]:
        """What Themi said to a tap or a command, that only they see."""
        with self._lock:
            return [c for c in self.state.calls if interaction["token"] in c.path and c.ok]

    # ----- the web API --------------------------------------------------------------------

    async def _api(self, path: str, request: Request) -> Response:
        path = f"/{path}"
        body: Any = None
        file: bytes | None = None
        if request.headers.get("content-type", "").startswith("multipart/"):
            form = await request.form()
            body = json.loads(str(form["payload_json"]))
            upload = form["files[0]"]
            assert not isinstance(upload, str)
            file = await upload.read()
        elif raw := await request.body():
            body = json.loads(raw)
        call = Call(request.method, path, body, file, ok=False)
        with self._lock:
            self.state.calls.append(call)
            if request.headers.get("authorization") != f"Bot {TOKEN}":
                return _no(401, 0, "401: Unauthorized")
            for failure in self.state.failures:
                method, ending, status, code, wait = failure
                if method == request.method and path.endswith(ending):
                    self.state.failures.remove(failure)
                    extra = {"retry_after": wait} if status == 429 else {}
                    return _no(status, code, "queued", **extra)
            try:
                answer = self._result(request.method, path, body, file, dict(request.query_params))
            except _Refusal as exc:
                return _no(exc.status, exc.code, str(exc))
            call.ok = True
            for lost in self.state.lost:
                if lost[0] == request.method and path.endswith(lost[1]):
                    self.state.lost.remove(lost)
                    return Response(status_code=502)
        if answer is None:
            return Response(status_code=204)
        return JSONResponse(answer)

    def _result(
        self, method: str, path: str, body: Any, file: bytes | None, query: dict[str, str]
    ) -> Any:
        steps = path.strip("/").split("/")
        match (method, *steps):
            case ("GET", "applications", "@me"):
                return {"id": APP, "name": "Themi", "bot": {"id": THEMI}}
            case ("PUT", "applications", _, "commands"):
                return body
            case ("GET", "users", "@me", "guilds"):
                return self.state.servers
            case ("GET", "gateway", "bot"):
                url = f"ws://127.0.0.1:{self._background.port}/gateway"
                left = {"remaining": self.state.sign_ins_left, "reset_after": 5000, "total": 1000}
                return {"url": url, "shards": 1, "session_start_limit": left}
            case ("POST", "users", "@me", "channels"):
                channel = self.dm_channel(body["recipient_id"])
                before = self.state.messages.get(channel) or []
                return {"id": channel, "last_message_id": before[-1]["id"] if before else None}
            case ("GET", "channels", channel):
                hidden = [{"id": SERVER, "type": 0, "allow": "0", "deny": str(SEE)},
                          {"id": ERIN, "type": 1, "allow": str(SEE), "deny": "0"}]  # fmt: skip
                rules = hidden if channel == SECRET_CHANNEL else []
                return {"id": channel, "guild_id": SERVER, "permission_overwrites": rules}
            case ("GET", "guilds", guild):
                roles = [{"id": guild, "permissions": str(SEE)}]
                return {"id": guild, "name": "Home", "owner_id": "42", "roles": roles}
            case ("GET", "guilds", _, "members", user):
                if user not in self.state.in_server:
                    raise _Refusal(404, 10007, "Unknown Member")
                return {"user": self._person(user), "roles": []}
            case ("GET", "channels", channel, "messages"):
                after = int(query.get("after", 0))
                found = [m for m in self.state.messages.get(channel, []) if int(m["id"]) > after]
                return found[: int(query.get("limit", 50))][::-1]  # the newest first
            case ("GET", "channels", channel, "messages", message):
                return self._find(channel, message)
            case ("POST", "channels", channel, "messages"):
                return self._post(channel, body, file)
            case ("PATCH", "channels", channel, "messages", message):
                _check(body)
                found = self._find(channel, message)
                found.update(body)
                return found
            case ("DELETE", "channels", channel, "messages", message):
                self.state.messages[channel].remove(self._find(channel, message))
                return None
            case ("POST", "interactions", _, _, "callback"):
                self.state.acknowledged.add(steps[2])
                return None
            case (_, "webhooks", _, token, *_):
                if token not in self.state.acknowledged:
                    raise _Refusal(404, 10015, "Unknown Webhook")
                return None if method == "DELETE" else {"id": self.next_id()}
            case ("POST", "channels", _, "typing") | ("PUT", "channels", *_):
                return None
        raise _Refusal(404, 0, f"the fake has no {method} {path}")

    def _find(self, channel: str, message: str) -> dict[str, Any]:
        for m in self.state.messages.get(channel, []):
            if m["id"] == message:
                return m
        raise _Refusal(404, 10008, "Unknown Message")

    def _post(self, channel: str, body: dict[str, Any], file: bytes | None) -> dict[str, Any]:
        _check(body)
        user = channel[1:]
        if channel.startswith("3") and user not in self.state.in_server and user != STRANGER:
            raise _Refusal(403, 50278, "Cannot send messages to this user: no mutual guilds")
        nonce = str(body.get("nonce") or "")
        if body.get("enforce_nonce") and nonce in self.state.nonces:
            return self.state.nonces[nonce]
        message = {
            **body,
            "id": self.next_id(),
            "channel_id": channel,
            "author": self._person(THEMI),
            "timestamp": clock.now().isoformat(),
            "attachments": [{"id": "1", "data": len(file)}] if file is not None else [],
        }
        self.state.messages.setdefault(channel, []).append(message)
        if nonce:
            self.state.nonces[nonce] = message
        return message

    async def _file(self, file_id: str, request: Request) -> Response:
        if request.headers.get("authorization"):
            return Response(status_code=400)  # the token has no business here
        if file_id in self.state.gone or file_id not in self.state.files:
            return Response(status_code=404)
        return Response(self.state.files[file_id], media_type="application/octet-stream")

    # ----- the Gateway --------------------------------------------------------------------

    async def _gateway(self, websocket: WebSocket) -> None:
        await websocket.accept()
        await websocket.send_json({"op": 10, "d": {"heartbeat_interval": self.heartbeat_ms}})
        try:
            while True:
                said = json.loads(await websocket.receive_text())
                if said["op"] == 1:
                    self.state.beats += 1
                    if self.state.answers_beats:
                        await websocket.send_json({"op": 11})
                elif said["op"] in (2, 6) and not await self._signed_in(websocket, said):
                    return
        except (WebSocketDisconnect, RuntimeError):
            with self._lock:
                if self._socket is not None and self._socket[0] is websocket:
                    self._socket = None

    async def _signed_in(self, websocket: WebSocket, said: dict[str, Any]) -> bool:
        fresh = said["op"] == 2
        self.state.sign_ins.append("identify" if fresh else "resume")
        if said["d"]["token"] != TOKEN:
            await websocket.close(4004)
            return False
        if self.state.close_next:
            await websocket.close(self.state.close_next.pop(0))
            return False
        if self.state.invalid_next:
            await websocket.send_json({"op": 9, "d": self.state.invalid_next.pop(0)})
            return True
        if fresh:
            self.state.log.clear()
            url = f"ws://127.0.0.1:{self._background.port}/gateway"
            ready = {"user": self._person(THEMI), "application": {"id": APP}, "guilds": [],
                     "session_id": f"session-{self.next_id()}",
                     "resume_gateway_url": url}  # fmt: skip
            self.state.log.append({"op": 0, "t": "READY", "s": 1, "d": ready})
            await websocket.send_json(self.state.log[0])
        else:
            missed = [e for e in self.state.log if e["s"] > (said["d"]["seq"] or 0)]
            for event in missed:
                await websocket.send_json(event)
            await websocket.send_json({"op": 0, "t": "RESUMED", "s": len(self.state.log), "d": {}})
        with self._lock:
            self._socket = (websocket, asyncio.get_running_loop())
        return True

    @property
    def connected(self) -> bool:
        return self._socket is not None

    def _on_the_socket(self, make: Any) -> None:
        assert self._socket is not None
        websocket, loop = self._socket
        asyncio.run_coroutine_threadsafe(make(websocket), loop).result(5)

    def push(self, kind: str, data: dict[str, Any]) -> None:
        """An event: over the connection if there is one, and kept for a resume either way."""
        with self._lock:
            event = {"op": 0, "t": kind, "s": len(self.state.log) + 1, "d": data}
            self.state.log.append(event)
        if self._socket is not None:
            self._on_the_socket(lambda ws: ws.send_json(event))

    def drop(self, code: int = 1006) -> None:
        """The connection ends."""
        socket, self._socket = self._socket, self._socket
        assert socket is not None
        self._on_the_socket(lambda ws: ws.close(4000 if code == 1006 else code))
        self._socket = None

    def ask_to_reconnect(self) -> None:
        self._on_the_socket(lambda ws: ws.send_json({"op": 7, "d": None}))
        self._socket = None


class _Refusal(Exception):
    def __init__(self, status: int, code: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def _no(status: int, code: int, message: str, **extra: Any) -> JSONResponse:
    return JSONResponse({"code": code, "message": message, **extra}, status_code=status)


def _check(body: dict[str, Any]) -> None:
    """Discord's own limits."""
    embeds = body.get("embeds") or []
    rows = body.get("components") or []
    fits = (
        len(body.get("content") or "") <= 2000
        and sum(len(e["description"]) for e in embeds) <= 4096
        and len(rows) <= 5
        and all(len(row["components"]) <= 5 for row in rows)
        and all(1 <= len(b["label"]) <= 80 for row in rows for b in row["components"])
        and len(str(body.get("nonce") or "")) <= 25
    )
    if not fits:
        raise _Refusal(400, 50035, "Invalid Form Body")
    if body.get("allowed_mentions") != {"parse": []}:
        raise _Refusal(400, 0, "the fake wants mentions off")


def shown(message: dict[str, Any]) -> str:
    """The words of a message, as someone reads them (the escapes gone)."""
    embeds = message.get("embeds") or []
    text = message.get("content") or "".join(e["description"] for e in embeds)
    out, skip = [], False
    for i, char in enumerate(text):
        if char == "\\" and not skip and i + 1 < len(text):
            skip = True
            continue
        skip = False
        out.append(char)
    return "".join(out)


@pytest.fixture(scope="session")
def _fake_discord_server() -> Iterator[FakeDiscord]:
    server = FakeDiscord()
    server.start()
    yield server
    server.stop()


@pytest.fixture
def fake_discord(_fake_discord_server: FakeDiscord) -> FakeDiscord:
    _fake_discord_server.reset()
    return _fake_discord_server
