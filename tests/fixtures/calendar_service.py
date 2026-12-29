"""IN1: what every calendar service does for Themi, as tests see it, and today's Google
Calendar behind it.

`CalendarService` is a person's calendars seen from both sides, as `mail_service.py` is their
mailbox: theirs, and Themi's (the calls in the Calendar Plan's "What a service provides").
`tests/integration/test_calendar_services.py` runs the same tests on each one in `SERVICES`,
and asks `can`, never the service's name.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fixtures.family import SeededFamily
from tests.fixtures.mail_service import ADDRESS
from tests.integration.test_gmail_sync import Rig
from themi.localtime import to_utc_iso
from themi.mail import AccessLost, NotAnswering
from themi_google.connectors.gcal import CalendarSync
from themi_google.connectors.gcal.busy import _entry
from themi_google.connectors.gcal.client import (
    CalendarAuthError,
    CalendarClient,
    CalendarError,
    CalendarNotFound,
)
from themi_google.connectors.google import GoogleAccounts, GoogleOAuth

HOME = ZoneInfo("America/Los_Angeles")
When = datetime | date  # a date is an all-day event


@dataclass(frozen=True)
class Can:
    write: bool = True
    move: bool = True  # an event moves to another calendar in one step
    make_calendar: bool = True
    quiet: bool = True  # an event with guests changes without telling them


@dataclass(frozen=True)
class Event:
    """An event as Themi reads it."""

    id: str
    title: str
    starts: datetime
    ends: datetime
    place: str
    notes: str
    all_day: bool
    call: bool
    busy: bool
    guests: int
    repeats: bool
    mark: str | None  # Themi's own, when Themi made it


class CalendarService(Protocol):
    can: Can
    main: str  # the id of the person's own calendar

    # ----- the person's side -----
    def has_calendar(self, name: str, *, read_only: bool = False) -> str: ...
    def has_event(
        self,
        title: str,
        starts: When,
        ends: When,
        *,
        calendar: str = "",
        place: str = "",
        notes: str = "",
        guests: Sequence[str] = (),
        free: bool = False,
        declined: bool = False,
        call: bool = False,
        repeats: Sequence[str] = (),  # RRULE and EXDATE lines
    ) -> str: ...
    def guests_of(self, event: str) -> list[str]: ...
    def moves_one_date(self, event: str, starts: datetime, to: datetime) -> None: ...
    def guests_told(self) -> int: ...  # how many times the service wrote to an event's guests
    def loses_an_answer(self, doing: str) -> None: ...  # "add" | "change" | "remove"
    def breaks(self) -> None: ...
    def refuses(self) -> None: ...

    # ----- Themi's side -----
    async def calendars(self) -> dict[str, tuple[str, bool]]: ...  # id: (name, writable)
    async def make_calendar(self, name: str) -> str: ...
    async def read(self, starts: datetime, ends: datetime, calendar: str = "") -> list[Event]: ...
    async def get(self, event: str, calendar: str = "") -> Event | None: ...
    async def add(
        self, key: str, title: str, starts: When, ends: When, *, mark: str, calendar: str = ""
    ) -> str: ...
    async def change(
        self,
        event: str,
        *,
        title: str | None = None,
        times: tuple[datetime, datetime] | None = None,
    ) -> None: ...
    async def remove(self, event: str, calendar: str = "") -> None: ...
    async def move(self, event: str, to: str) -> str: ...  # its id there


@asynccontextmanager
async def _said_plainly() -> AsyncIterator[None]:
    try:
        yield
    except CalendarAuthError as exc:
        raise AccessLost from exc
    except CalendarNotFound:
        raise
    except CalendarError as exc:
        raise NotAnswering from exc


def _edge(when: When) -> dict[str, str]:
    if isinstance(when, datetime):
        return {"dateTime": when.isoformat(), "timeZone": str(HOME)}
    return {"date": when.isoformat()}


ENDPOINT = {"add": "insert", "change": "update", "remove": "delete"}


class GoogleCalendarService:
    """Today's Google Calendar client, as a service. IN5 and IN6a put the real one here."""

    can = Can()
    main = "primary"

    def __init__(self, fake: FakeGcal, sync: CalendarSync, account_id: int) -> None:
        self.fake = fake
        self.sync = sync
        self.account_id = account_id
        self.client: CalendarClient = sync.client(account_id)

    @classmethod
    async def linked(cls, request: pytest.FixtureRequest) -> GoogleCalendarService:
        family: SeededFamily = request.getfixturevalue("family")
        google, gmail = (
            request.getfixturevalue("fake_google"),
            request.getfixturevalue("fake_gmail"),
        )
        fake: FakeGcal = request.getfixturevalue("fake_gcal")
        rig = Rig(family, google, gmail)
        account = await rig.link(family.erin, ADDRESS)
        oauth = GoogleOAuth(family.db, family.store.cipher, fake.config())
        return cls(
            fake, CalendarSync(family.store, GoogleAccounts(family.store, oauth)), account.id
        )

    # ----- the person's side -----

    def has_calendar(self, name: str, *, read_only: bool = False) -> str:
        return self.fake.add_calendar(ADDRESS, name, "reader" if read_only else "owner")

    def has_event(
        self,
        title: str,
        starts: When,
        ends: When,
        *,
        calendar: str = "",
        place: str = "",
        notes: str = "",
        guests: Sequence[str] = (),
        free: bool = False,
        declined: bool = False,
        call: bool = False,
        repeats: Sequence[str] = (),
    ) -> str:
        extra: dict[str, Any] = {"location": place, "description": notes}
        if guests:
            extra["attendees"] = [{"email": ADDRESS, "self": True}, *({"email": g} for g in guests)]
        if call:
            extra["hangoutLink"] = "https://meet.google.com/abc-defg-hij"
        if repeats:
            extra["recurrence"] = list(repeats)
        made = self.fake.add_event(
            ADDRESS,
            starts.isoformat(),
            ends.isoformat(),
            summary=title,
            all_day=not isinstance(starts, datetime),
            transparency="transparent" if free else "opaque",
            declined=declined,
            calendar=calendar or self.main,
            **extra,
        )
        found = self.fake.find(ADDRESS, made)
        assert found is not None
        for edge in ("start", "end"):
            if "dateTime" in found[1][edge]:
                found[1][edge]["timeZone"] = str(HOME)
        return made

    def guests_of(self, event: str) -> list[str]:
        found = self.fake.find(ADDRESS, event)
        assert found is not None
        return [a["email"] for a in found[1].get("attendees", []) if not a.get("self")]

    def moves_one_date(self, event: str, starts: datetime, to: datetime) -> None:
        instance = self.fake.instance_id(event, starts.isoformat())
        found = self.fake.find(ADDRESS, instance)
        assert found is not None
        length = datetime.fromisoformat(found[1]["end"]["dateTime"]) - starts
        moved = {**found[1], "start": _edge(to), "end": _edge(to + length)}
        cal = self.fake.calendars[ADDRESS][found[0]]
        cal.exceptions.setdefault(event, {})[instance] = moved

    def guests_told(self) -> int:
        return sum(how == "all" for _, how in self.fake.sent_updates)

    def loses_an_answer(self, doing: str) -> None:
        self.fake.lose_answer(ENDPOINT[doing])

    def breaks(self) -> None:
        for endpoint in ("list_events", "get", "update"):
            self.fake.fail(endpoint, 503)

    def refuses(self) -> None:
        for endpoint in ("list_events", "insert", "update"):
            self.fake.fail(endpoint, 401, times=2)  # and again with a fresh token

    # ----- Themi's side -----

    async def calendars(self) -> dict[str, tuple[str, bool]]:
        async with _said_plainly():
            return {
                c["id"]: (c["summary"], c["accessRole"] in ("owner", "writer"))
                for c in await self.client.calendars()
            }

    async def make_calendar(self, name: str) -> str:
        async with _said_plainly():
            return str((await self.client.create_calendar(name, str(HOME)))["id"])

    async def read(self, starts: datetime, ends: datetime, calendar: str = "") -> list[Event]:
        async with _said_plainly():
            found = await self.client.list_events(
                calendar or self.main, to_utc_iso(starts), to_utc_iso(ends)
            )
        return sorted((e for f in found if (e := _event(f))), key=lambda e: e.starts)

    async def get(self, event: str, calendar: str = "") -> Event | None:
        async with _said_plainly():
            try:
                return _event(await self.client.get_event(calendar or self.main, event))
            except CalendarNotFound:
                return None

    async def add(
        self, key: str, title: str, starts: When, ends: When, *, mark: str, calendar: str = ""
    ) -> str:
        body = {
            "summary": title,
            "start": _edge(starts),
            "end": _edge(ends),
            "extendedProperties": {"private": {"themi": mark}},
        }
        async with _said_plainly():
            await self.sync.upsert(self.account_id, calendar or self.main, key, body)
        return key

    async def change(
        self,
        event: str,
        *,
        title: str | None = None,
        times: tuple[datetime, datetime] | None = None,
    ) -> None:
        async with _said_plainly():
            body = await self.client.get_event(self.main, event)
            if title is not None:
                body["summary"] = title
            if times is not None:
                body["start"], body["end"] = _edge(times[0]), _edge(times[1])
            await self.client.update_event(self.main, event, body)

    async def remove(self, event: str, calendar: str = "") -> None:
        async with _said_plainly():
            await self.client.delete_event(calendar or self.main, event, send_updates="none")

    async def move(self, event: str, to: str) -> str:
        async with _said_plainly():
            return str((await self.client.move_event(self.main, event, to))["id"])


def _event(raw: dict[str, Any]) -> Event | None:
    e = _entry(raw, HOME)
    if e is None:
        return None
    return Event(
        e["event_id"],
        e["title"],
        e["starts_at"],
        e["ends_at"],
        e["location"],
        e["notes"],
        e["all_day"],
        e["video"],
        e["busy"],
        e["guests"],
        e["recurring"],
        e["source"],
    )


HOUR = timedelta(hours=1)

SERVICES: dict[str, Callable[[pytest.FixtureRequest], Any]] = {
    "google": GoogleCalendarService.linked
}
