"""IN1: what every calendar service does for Themi, as tests see it, and today's Google
Calendar behind it.

`CalendarService` is a person's calendars seen from both sides, as `mail_service.py` is their
mailbox: theirs, and Themi's (the calls in the Calendar Plan's "What a service provides").
`tests/integration/test_calendar_services.py` runs the same tests on each one in `SERVICES`,
and asks `can`, never the service's name.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fixtures.family import SeededFamily
from tests.fixtures.mail_service import ADDRESS
from tests.integration.test_gmail_sync import Rig
from themi.accounts import LinkedAccount
from themi.calendars import MAIN, Can, Change, Draft, Event, EventNotFound
from themi.calendars.hub import on_calendar
from themi_google.connectors.gcal import CalendarSync
from themi_google.connectors.gcal.service import GoogleCalendarService as Google
from themi_google.connectors.google import GoogleAccounts, GoogleOAuth

HOME = ZoneInfo("America/Los_Angeles")
When = datetime | date  # a date is an all-day event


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
    def renames(self, event: str, title: str) -> None: ...  # they change it themselves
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
        meanwhile: Callable[[], None] = ...,  # what happens between Themi reading and writing
    ) -> None: ...
    async def remove(self, event: str, calendar: str = "") -> None: ...
    async def move(self, event: str, to: str) -> str: ...  # its id there


def _edge(when: When) -> dict[str, str]:
    if isinstance(when, datetime):
        return {"dateTime": when.isoformat(), "timeZone": str(HOME)}
    return {"date": when.isoformat()}


ENDPOINT = {"add": "insert", "change": "update", "remove": "delete"}


class GoogleCalendarService:
    """Google Calendar. Themi's side is the hub's own."""

    can = Google.can
    main = MAIN

    def __init__(self, fake: FakeGcal, sync: CalendarSync, account: LinkedAccount) -> None:
        self.fake = fake
        self.theirs = Google(sync).open(account, HOME)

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
        return cls(fake, CalendarSync(family.store, GoogleAccounts(family.store, oauth)), account)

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

    def renames(self, event: str, title: str) -> None:
        found = self.fake.find(ADDRESS, event)
        assert found is not None
        found[1]["summary"] = title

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
        return {c.id: (c.name, c.writable) for c in await self.theirs.calendars()}

    async def read(self, starts: datetime, ends: datetime, calendar: str = "") -> list[Event]:
        found = await self.theirs.read(calendar or self.main, starts, ends)
        return sorted((e for e in found if on_calendar(e)), key=lambda e: e.starts)

    async def get(self, event: str, calendar: str = "") -> Event | None:
        try:
            return await self.theirs.get(calendar or self.main, event)
        except EventNotFound:
            return None

    async def make_calendar(self, name: str) -> str:
        return await self.theirs.make_calendar(name)

    async def add(
        self, key: str, title: str, starts: When, ends: When, *, mark: str, calendar: str = ""
    ) -> str:
        draft = Draft(title, starts, ends, mark=mark)
        return (await self.theirs.add(calendar or self.main, key, draft))[0]

    async def change(
        self,
        event: str,
        *,
        title: str | None = None,
        times: tuple[datetime, datetime] | None = None,
        meanwhile: Callable[[], None] = lambda: None,
    ) -> None:
        read = await self.theirs.get(self.main, event)
        meanwhile()
        await self.theirs.change(self.main, read, Change(title=title, times=times))

    async def remove(self, event: str, calendar: str = "") -> None:
        await self.theirs.remove(calendar or self.main, event)

    async def move(self, event: str, to: str) -> str:
        return await self.theirs.move(self.main, event, to)


HOUR = timedelta(hours=1)

SERVICES: dict[str, Callable[[pytest.FixtureRequest], Any]] = {
    "google": GoogleCalendarService.linked
}
