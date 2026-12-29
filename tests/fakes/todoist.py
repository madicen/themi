"""A local fake of Todoist (API v1; IN18): whose a token is, an Inbox and another project.

    fake_todoist.token("erin@todoist.example")            # their API token
    fake_todoist.add("erin@todoist.example", "Milk")      # said to a watch: the Inbox
    fake_todoist.titles("erin@todoist.example")           # what's still open in the Inbox

Pages are small and newest first, as the real one promises no order.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from itertools import count
from typing import Any

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from tests.fakes._server import BackgroundServer
from themi import clock
from themi.connectors.todoist import Todoist

INBOX, WORK = "inbox", "work"
PAGE = 2


class FakeTodoist:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._background = BackgroundServer(self._app())
        self.reset()

    def _app(self) -> FastAPI:
        app = FastAPI()
        app.add_api_route("/api/v1/user", self._user, methods=["GET"])
        app.add_api_route("/api/v1/tasks", self._tasks, methods=["GET"])
        app.add_api_route("/api/v1/tasks/{task_id}/close", self._close, methods=["POST"])
        return app

    def client(self) -> Todoist:
        return Todoist(self._background.url)

    def start(self) -> None:
        self._background.start()

    def stop(self) -> None:
        self._background.stop()

    def reset(self) -> None:
        self._ids = count(1)
        self.tasks: dict[str, dict[str, dict[str, Any]]] = {}  # address -> id -> task
        self.refusing: set[str] = set()
        self.down = False
        self.fail_closing = 0

    # ----- the person's side ------------------------------------------------------------

    def token(self, address: str) -> str:
        self.tasks.setdefault(address, {})
        return f"token-of-{address}"

    def add(self, address: str, content: str, *, project: str = INBOX, **said: Any) -> str:
        task_id = f"6X{next(self._ids)}"
        self.tasks.setdefault(address, {})[task_id] = {
            "id": task_id, "content": content, "description": "", "project_id": project,
            "parent_id": None, "due": None, "checked": False, "is_deleted": False,
            "added_at": f"{clock.now():%Y-%m-%dT%H:%M:%S.%f}Z", **said,
        }  # fmt: skip
        return task_id

    def titles(self, address: str, project: str = INBOX, *, done: bool = False) -> list[str]:
        return [
            t["content"] for t in self.tasks[address].values()
            if t["project_id"] == project and t["checked"] == done
        ]  # fmt: skip

    # ----- the API ----------------------------------------------------------------------

    def _whose(self, request: Request) -> str | Response:
        address = request.headers.get("Authorization", "").removeprefix("Bearer token-of-")
        if self.down:
            return Response(status_code=503)
        if address not in self.tasks or address in self.refusing:
            return Response("Forbidden", status_code=401)
        return address

    async def _user(self, request: Request) -> Response:
        address = self._whose(request)
        if isinstance(address, Response):
            return address
        return JSONResponse({"id": "1", "email": address.title(), "inbox_project_id": INBOX})

    async def _tasks(self, request: Request) -> Response:
        address, asked = self._whose(request), request.query_params
        if isinstance(address, Response):
            return address
        assert int(asked["limit"]) <= 200
        here = [
            t for t in reversed(self.tasks[address].values())
            if t["project_id"] == asked["project_id"] and not t["checked"]
        ]  # fmt: skip
        done = int(asked.get("cursor", 0))
        more = str(done + PAGE) if here[done + PAGE :] else None
        return JSONResponse({"results": here[done : done + PAGE], "next_cursor": more})

    async def _close(self, request: Request, task_id: str) -> Response:
        address = self._whose(request)
        if isinstance(address, Response):
            return address
        with self._lock:
            if self.fail_closing:
                self.fail_closing -= 1
                return Response(status_code=500)
            tasks = self.tasks[address]
            if task_id not in tasks:
                return Response(status_code=404)
            for task in tasks.values():
                if task_id in (task["id"], task["parent_id"]):
                    task["checked"] = True
        return Response(status_code=204)


@pytest.fixture(scope="session")
def _fake_todoist_server() -> Iterator[FakeTodoist]:
    server = FakeTodoist()
    server.start()
    yield server
    server.stop()


@pytest.fixture
def fake_todoist(_fake_todoist_server: FakeTodoist) -> FakeTodoist:
    _fake_todoist_server.reset()
    return _fake_todoist_server
