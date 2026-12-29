"""A local fake of Microsoft (IN11a): signing in, and the parts of Graph that Themi asks.

    async def test_signing_in(fake_microsoft, ...):
        fake_microsoft.add_account("erin@outlook.example")
        back = fake_microsoft.consent(url, "erin@outlook.example")   # as if Erin accepted

It checks what Microsoft checks: the app's id and secret, a registered address to come back to,
a code that works once, the PKCE verifier. Stricter than Microsoft in two ways, so a slip shows:
a refresh token works once (Microsoft gives a new one and lets the old one go on for a while),
and a request that doesn't ask for lasting ids is refused.

What changed in an inbox comes newest first, a page at a time, as Microsoft promises no order.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from email import message_from_bytes, policy
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from tests.fakes._server import BackgroundServer
from tests.fakes.outlook_calendar import Calendars
from themi import clock
from themi.storage.secrets import Secret
from themi_microsoft.sign_in import MicrosoftConfig

CLIENT_ID = "11111111-2222-3333-4444-555555555555"
CLIENT_SECRET = "fake-microsoft-secret"
REDIRECT_URI = "http://themi.test/auth/microsoft/callback"
INBOX, ARCHIVE, DELETED, WORK = "AQinbox=", "AQarchive=", "AQdeleted=", "AQwork="
NAMED = {"inbox": INBOX, "archive": ARCHIVE, "deleteditems": DELETED}


@dataclass
class Kept:
    raw: bytes
    received: datetime
    folder: str = INBOX
    read: bool = False
    other: bool = False


@dataclass
class Mailbox:
    messages: dict[str, Kept] = field(default_factory=dict)
    changed: list[str] = field(default_factory=list)  # ids, as things happened to them
    known_from: int = 0  # places before this are forgotten

    def deliver(self, raw: bytes, at: datetime, folder: str = INBOX, other: bool = False) -> str:
        message_id = f"AAk/{len(self.messages) + 1}+{secrets.token_hex(4)}="
        self.messages[message_id] = Kept(raw, at, folder, other=other)
        self.changed.append(message_id)
        return message_id

    def change(self, message_id: str, **to: Any) -> None:
        for name, value in to.items():
            setattr(self.messages[message_id], name, value)
        self.changed.append(message_id)

    def delete(self, message_id: str) -> None:
        del self.messages[message_id]
        self.changed.append(message_id)


class People:
    """An account's contacts (IN13): the main folder's, and one folder they made."""

    def __init__(self) -> None:
        self.folders: dict[str, list[dict[str, Any]]] = {"main": [], "AQfriends=": []}
        self.asked = 0

    def add(self, name: str, *, folder: str = "main", **said: Any) -> None:
        about = {"id": f"AAc{secrets.token_hex(4)}=", "displayName": name, "homePhones": [],
                 "businessPhones": [], "mobilePhone": None, "emailAddresses": []}  # fmt: skip
        self.folders[folder].append({**about, **said})

    def answer(self, request: Request, path: str) -> Response | None:
        if path == "me/contactFolders":
            return JSONResponse({"value": [{"id": i} for i in self.folders if i != "main"]})
        folder = "main" if path == "me/contacts" else path.split("/")[2] if (
            path.startswith("me/contactFolders/")) else ""  # fmt: skip
        if not folder:
            return None
        self.asked += 1
        asked = request.query_params
        done, wanted = int(asked.get("$skip", 0)), asked["$select"].split(",")
        here = self.folders[folder]
        body: dict[str, Any] = {
            "value": [{k: p.get(k) for k in wanted} for p in here[done : done + 2]]  # a small page
        }
        if here[done + 2 :]:
            after = request.url.include_query_params(**{"$skip": done + 2})
            body["@odata.nextLink"] = str(after)
        return JSONResponse(body)


class ToDo:
    """An account's lists in To Do (IN18): its own Tasks, its flagged emails, and one they made."""

    def __init__(self) -> None:
        self.lists: dict[str, dict[str, dict[str, Any]]] = {"AQflagged=": {}, "AQmade=": {},
                                                            "AQtasks=": {}}  # fmt: skip
        self.fail_completing = 0
        self.names = {"AQflagged=": "Flagged Emails", "AQmade=": "Packing", "AQtasks=": "Tasks"}
        self.writes: list[tuple[str, str]] = []  # (what, the task's title)

    def list(self, name: str) -> str:
        """Its id; made if there is none."""
        for list_id, called in self.names.items():
            if called == name:
                return list_id
        list_id = f"AQ{secrets.token_hex(4)}="
        self.lists[list_id], self.names[list_id] = {}, name
        return list_id

    def named(self, of: str, title: str) -> dict[str, Any]:
        return next(t for t in self.lists[of].values() if t["title"] == title)

    def add(self, title: str, *, to: str = "AQtasks=", **said: Any) -> str:
        task_id = f"AAt/{secrets.token_hex(4)}="
        about = {"id": task_id, "title": title, "status": "notStarted",
                 "createdDateTime": f"{clock.now():%Y-%m-%dT%H:%M:%S.%f}Z",
                 "body": {"content": "", "contentType": "text"}}  # fmt: skip
        self.lists[to][task_id] = {**about, **said}
        return task_id

    def titles(self, of: str = "AQtasks=", status: str = "notStarted") -> list[str]:
        return [t["title"] for t in self.lists[of].values() if t["status"] == status]

    def answer(self, request: Request, path: str, body: dict[str, Any]) -> Response | None:
        if path == "me/todo/lists" and request.method == "POST":
            return JSONResponse({"id": self.list(body["displayName"])}, 201)
        if path == "me/todo/lists":
            known = {"AQflagged=": "flaggedEmails", "AQtasks=": "defaultList"}
            return JSONResponse(
                {"value": [{"id": i, "wellknownListName": known.get(i, "none"),
                            "displayName": self.names[i]}
                           for i in self.lists]}
            )  # fmt: skip
        if not path.startswith("me/todo/lists/"):
            return None
        list_id, _, task_id = path.removeprefix("me/todo/lists/").partition("/tasks")
        here = self.lists[list_id]
        if not task_id and request.method == "POST":
            self.writes.append(("add", body["title"]))
            return JSONResponse(here[self.add(body["title"], to=list_id)], 201)
        if not task_id:
            asked = request.query_params
            assert asked["$filter"] == "status ne 'completed'"
            done = int(asked.get("$skip", 0))
            left = [t for t in reversed(here.values()) if t["status"] != "completed"]
            page: dict[str, Any] = {"value": left[done : done + 2]}  # a small page
            if left[done + 2 :]:
                after = request.url.include_query_params(**{"$skip": done + 2})
                page["@odata.nextLink"] = str(after)
            return JSONResponse(page)
        task = here.get(task_id.removeprefix("/"))
        if task is None:
            return _refused(404, "ErrorItemNotFound")
        if request.method == "GET":
            return JSONResponse(task)
        if request.method == "DELETE":
            self.writes.append(("delete", task["title"]))
            del here[task["id"]]
            return Response(status_code=204)
        if self.fail_completing:
            self.fail_completing -= 1
            return _refused(500, "generalException")
        assert request.method == "PATCH" and body == {"status": "completed"}
        self.writes.append(("complete", task["title"]))
        task.update(body)
        return JSONResponse(task)


@dataclass
class _Code:
    address: str
    redirect_uri: str
    challenge: str
    scopes: tuple[str, ...]


@dataclass
class State:
    mail: dict[str, Mailbox] = field(default_factory=dict)
    calendars: dict[str, Calendars] = field(default_factory=dict)
    people: dict[str, People] = field(default_factory=dict)
    todo: dict[str, ToDo] = field(default_factory=dict)
    codes: dict[str, _Code] = field(default_factory=dict)
    refresh_tokens: dict[str, tuple[str, tuple[str, ...]]] = field(default_factory=dict)
    access_tokens: dict[str, tuple[str, datetime]] = field(default_factory=dict)
    token_requests: list[dict[str, str]] = field(default_factory=list)
    refusing: set[str] = field(default_factory=set)  # addresses whose access was taken back
    secret_over: bool = False
    down: bool = False
    fail_next: int = 0  # requests of Graph
    slow_down: int | None = None  # the next request only


def _refused(status: int, code: str, **headers: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": code}}, status, headers=headers)


def _denied(error: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": error, "error_description": "AADSTS0000"}, status)


class FakeMicrosoft:
    def __init__(self) -> None:
        self.state = State()
        self._lock = threading.Lock()
        self.app = FastAPI()
        self.app.add_api_route("/login/token", self._token, methods=["POST"])
        self.app.add_api_route(
            "/v1.0/{path:path}", self._graph, methods=["GET", "POST", "PATCH", "DELETE"]
        )
        self._background = BackgroundServer(self.app)

    @property
    def url(self) -> str:
        return self._background.url

    def config(self) -> MicrosoftConfig:
        return MicrosoftConfig(
            CLIENT_ID, Secret(CLIENT_SECRET),
            login_url=f"{self.url}/login", graph_url=f"{self.url}/v1.0",
        )  # fmt: skip

    def start(self) -> None:
        self._background.start()

    def stop(self) -> None:
        self._background.stop()

    def reset(self) -> None:
        self.state = State()

    # ----- the person's side ------------------------------------------------------------

    def add_account(self, address: str) -> Mailbox:
        self.state.people.setdefault(address, People())
        self.state.todo.setdefault(address, ToDo())
        self.state.calendars.setdefault(address, Calendars(address))
        return self.state.mail.setdefault(address, Mailbox())

    def consent(self, url: str, address: str, scopes: tuple[str, ...] | None = None) -> str:
        """They pick `address` and accept; where that sends the browser. `scopes`: only these."""
        asked = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
        assert urlparse(url).path == "/login/authorize"
        assert asked["client_id"] == CLIENT_ID and asked["response_type"] == "code"
        assert asked["redirect_uri"] == REDIRECT_URI, asked["redirect_uri"]
        assert asked["code_challenge_method"] == "S256" and asked["code_challenge"]
        given = tuple(s for s in asked["scope"].split() if scopes is None or s in scopes)
        self.add_account(address)
        code = secrets.token_urlsafe(16)
        self.state.codes[code] = _Code(
            address, asked["redirect_uri"], asked["code_challenge"], given
        )
        return f"{REDIRECT_URI}?{urlencode({'code': code, 'state': asked['state']})}"

    def take_back(self, address: str) -> None:
        """As if they took Themi off their account's list of apps."""
        self.state.refusing.add(address)

    def let_in_again(self, address: str) -> None:
        self.state.refusing.discard(address)

    # ----- signing in ---------------------------------------------------------------------

    async def _token(self, request: Request) -> Response:
        form = {k: str(v) for k, v in (await request.form()).items()}
        with self._lock:
            state = self.state
            state.token_requests.append(form)
            if state.down:
                return Response(status_code=503)
            if (
                state.secret_over
                or form.get("client_id") != CLIENT_ID
                or form.get("client_secret") != CLIENT_SECRET
            ):
                return _denied("invalid_client", 401)
            if form.get("grant_type") == "authorization_code":
                code = state.codes.pop(form.get("code", ""), None)
                digest = hashlib.sha256(form.get("code_verifier", "").encode()).digest()
                challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
                if (
                    code is None
                    or challenge != code.challenge
                    or form.get("redirect_uri") != code.redirect_uri
                ):
                    return _denied("invalid_grant")
                address, scopes = code.address, code.scopes
            else:
                held = state.refresh_tokens.pop(form.get("refresh_token", ""), None)
                if held is None or held[0] in state.refusing:
                    return _denied("invalid_grant")
                address, scopes = held
            return JSONResponse(self._issue(address, scopes))

    def _issue(self, address: str, scopes: tuple[str, ...]) -> dict[str, Any]:
        access, refresh = f"access-{secrets.token_hex(8)}", f"refresh-{secrets.token_hex(8)}"
        self.state.access_tokens[access] = (address, clock.now() + timedelta(hours=1))
        body = {
            "token_type": "Bearer",
            "access_token": access,
            "expires_in": 3600,
            # Microsoft leaves offline_access out of what it says it gave
            "scope": " ".join(s for s in scopes if s != "offline_access"),
        }
        if "offline_access" in scopes:
            self.state.refresh_tokens[refresh] = (address, scopes)
            body["refresh_token"] = refresh
        return body

    # ----- Graph ------------------------------------------------------------------------------

    async def _graph(self, request: Request, path: str) -> Response:
        body = await request.json() if await request.body() else {}
        with self._lock:
            state = self.state
            if state.down:
                return _refused(500, "generalException")
            if state.fail_next:
                state.fail_next -= 1
                return _refused(503, "serviceNotAvailable")
            if state.slow_down is not None:
                seconds, state.slow_down = state.slow_down, None
                return _refused(429, "TooManyRequests", **{"Retry-After": str(seconds)})
            token = request.headers.get("Authorization", "").removeprefix("Bearer ")
            address, until = state.access_tokens.get(token, ("", clock.now()))
            if until <= clock.now() or address in state.refusing:
                return _refused(401, "InvalidAuthenticationToken")
            if path == "me":
                return JSONResponse({"mail": None, "userPrincipalName": address.title()})
            if 'IdType="ImmutableId"' not in request.headers.get("Prefer", ""):
                return _refused(400, "themiForgotLastingIds")
            about = state.calendars[address].answer(request, path, body)
            about = about or state.people[address].answer(request, path)
            about = about or state.todo[address].answer(request, path, body)
            if about is not None:
                return about
            return self._mail(request, state.mail[address], path, body)

    def _mail(self, request: Request, box: Mailbox, path: str, body: dict[str, Any]) -> Response:
        asked = request.query_params
        if path == "me/mailFolders/inbox":
            return JSONResponse({"id": INBOX})
        if path == "me/mailFolders/inbox/messages/delta":
            return self._delta(request, box, asked)
        # An id may have a slash in it, which the server has already undone
        message_id, _, verb = path.removeprefix("me/messages/").partition("=")
        message_id, verb = f"{message_id}=", verb.removeprefix("/")
        kept = box.messages.get(message_id)
        if kept is None:
            return _refused(404, "ErrorItemNotFound")
        if verb == "$value":
            return Response(kept.raw, media_type="text/plain")
        if verb == "move":
            box.change(message_id, folder=NAMED[body["destinationId"]])
            return JSONResponse({"id": message_id}, 201)
        if request.method == "PATCH":
            assert set(body) == {"isRead"}
            if kept.read != body["isRead"]:
                box.change(message_id, read=body["isRead"])
        return JSONResponse(self._shown(box, message_id, asked.get("$select", "id").split(",")))

    def _shown(self, box: Mailbox, message_id: str, wanted: list[str]) -> dict[str, Any]:
        kept = box.messages[message_id]
        about = {
            "id": message_id,
            "receivedDateTime": f"{kept.received:%Y-%m-%dT%H:%M:%SZ}",
            "isRead": kept.read,
            "parentFolderId": kept.folder,
            "inferenceClassification": "other" if kept.other else "focused",
            "webLink": "https://outlook.live.example/owa/?ItemID="
            + hashlib.sha256(message_id.encode()).hexdigest()[:20],
            "internetMessageId": str(
                message_from_bytes(kept.raw, policy=policy.default)["Message-ID"]
            ),
        }
        return {"id": message_id, **{k: about[k] for k in wanted}}

    def _delta(self, request: Request, box: Mailbox, asked: Any) -> Response:
        """A place is "<from>_<since>": how much had happened by then, and the filter it was
        begun with. A page is "<from>_<since>_<to>_<how many are given already>"."""
        given = asked.get("$skiptoken") or asked.get("$deltatoken")
        if given is None:
            what, how, moment = asked["$filter"].split(" ")
            assert (what, how) == ("receivedDateTime", "ge")
            begun, since, upto, done = -1, moment, len(box.changed), 0
        else:
            parts = given.split("_")
            begun, since = int(parts[0]), parts[1]
            upto, done = (int(parts[2]), int(parts[3])) if len(parts) > 2 else (
                len(box.changed), 0)  # fmt: skip
            if begun >= 0 and begun < box.known_from:
                return _refused(410, "syncStateNotFound")
        first = datetime.fromisoformat(since)
        items: list[dict[str, Any]] = []
        for message_id in dict.fromkeys(reversed(box.changed[max(begun, 0) : upto])):
            kept = box.messages.get(message_id)
            if kept is not None and kept.received < first:
                continue
            if kept is not None and kept.folder == INBOX:
                items.append(self._shown(box, message_id, ["receivedDateTime", "isRead"]))
            elif begun >= 0:
                items.append({"id": message_id, "@removed": {"reason": "deleted"}})
        size = int(request.headers["Prefer"].split("odata.maxpagesize=")[1].split(",")[0])
        page, rest = items[done : done + size], items[done + size :]
        where = f"{self.url}/v1.0/me/mailFolders/inbox/messages/delta"
        body: dict[str, Any] = {"value": page}
        if rest:
            token = f"{begun}_{since}_{upto}_{done + size}"
            body["@odata.nextLink"] = f"{where}?{urlencode({'$skiptoken': token})}"
        else:
            body["@odata.deltaLink"] = f"{where}?{urlencode({'$deltatoken': f'{upto}_{since}'})}"
        return JSONResponse(body)


@pytest.fixture(scope="session")
def _fake_microsoft_server() -> Iterator[FakeMicrosoft]:
    server = FakeMicrosoft()
    server.start()
    yield server
    server.stop()


@pytest.fixture
def fake_microsoft(_fake_microsoft_server: FakeMicrosoft) -> FakeMicrosoft:
    _fake_microsoft_server.reset()
    return _fake_microsoft_server
