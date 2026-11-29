"""A local fake of the Google People API's `people:searchContacts` (F66g).

    fake_people.add("erin@gmail.com", "Julie Moss", phones=["+1 303 555 0101"])
    fake_people.calls          # [(query, address)], the warm-up's empty query too
    fake_people.fail(403)      # the next search answers 403

Requests are authorised with access tokens from the fake Google; each address has its own
contacts. A search matches a contact whose name has a word starting with each query word.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from tests.fakes._server import BackgroundServer
from tests.fakes.google_oauth import FakeGoogle
from themi_google.connectors.google import GoogleConfig


class FakePeople:
    def __init__(self, google: FakeGoogle) -> None:
        self.google = google
        self._lock = threading.Lock()
        self.contacts: dict[str, list[dict[str, Any]]] = {}
        self.calls: list[tuple[str, str]] = []
        self.failures: list[int] = []
        self.app = FastAPI()
        self.app.add_api_route("/v1/people:searchContacts", self._search, methods=["GET"])
        self._background = BackgroundServer(self.app)

    @property
    def url(self) -> str:
        return self._background.url

    def config(self, base: GoogleConfig | None = None) -> GoogleConfig:
        return replace(base or self.google.config(), people_url=self.url)

    def start(self) -> None:
        self._background.start()

    def stop(self) -> None:
        self._background.stop()

    def reset(self) -> None:
        with self._lock:
            self.contacts, self.calls, self.failures = {}, [], []

    def add(
        self,
        address: str,
        name: str,
        *,
        phones: tuple[str, ...] | list[str] = (),
        emails: tuple[str, ...] | list[str] = (),
        birthday: tuple[int, int] | tuple[int, int, int] | None = None,  # (month, day[, year])
    ) -> None:
        person: dict[str, Any] = {
            "names": [{"displayName": name}],
            "phoneNumbers": [{"value": p} for p in phones],
            "emailAddresses": [{"value": e} for e in emails],
        }
        if birthday:
            date = {"month": birthday[0], "day": birthday[1]}
            if len(birthday) == 3:
                date["year"] = birthday[2]
            person["birthdays"] = [{"date": date}]
        self.contacts.setdefault(address.lower(), []).append(person)

    def fail(self, status: int) -> None:
        self.failures.append(status)

    def _search(self, request: Request) -> JSONResponse:
        token = request.headers.get("Authorization", "").removeprefix("Bearer ")
        address = self.google.state.access_tokens.get(token)
        query = request.query_params.get("query", "")
        self.calls.append((query, address or "?"))
        if address is None:
            return JSONResponse({"error": {"code": 401}}, status_code=401)
        if "names" not in request.query_params.get("readMask", ""):
            return JSONResponse({"error": {"code": 400}}, status_code=400)
        if self.failures:
            status = self.failures.pop(0)
            return JSONResponse({"error": {"code": status}}, status_code=status)
        if not query:
            return JSONResponse({})
        words = query.lower().split()
        found = [
            {"person": p}
            for p in self.contacts.get(address.lower(), [])
            if all(
                any(n.startswith(w) for n in p["names"][0]["displayName"].lower().split())
                for w in words
            )
        ]
        return JSONResponse({"results": found} if found else {})


@pytest.fixture(scope="session")
def _fake_people_server(_fake_google_server: FakeGoogle) -> Iterator[FakePeople]:
    server = FakePeople(_fake_google_server)
    server.start()
    yield server
    server.stop()


@pytest.fixture
def fake_people(_fake_people_server: FakePeople, fake_google: FakeGoogle) -> FakePeople:
    _fake_people_server.reset()
    return _fake_people_server
