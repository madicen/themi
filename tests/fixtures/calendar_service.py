"""IN1: what every calendar service does for Themi, as tests see it, and today's Google
Calendar behind it.

`CalendarService` is a person's calendars seen from both sides, as `mail_service.py` is their
mailbox: theirs, and Themi's (the calls in the Calendar Plan's "What a service provides").
`tests/integration/test_calendar_services.py` runs the same tests on each one in `SERVICES`,
and asks `can`, never the service's name.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import pytest

from tests.fakes.caldav import FakeCalDav
from tests.fakes.gcal_api import FakeGcal
from tests.fakes.microsoft import REDIRECT_URI as MICROSOFT_BACK
from tests.fakes.microsoft import FakeMicrosoft
from tests.fixtures.family import SeededFamily
from tests.fixtures.mail_service import ADDRESS
from tests.integration.test_gmail_sync import Rig
from themi import clock
from themi.accounts import LinkedAccount
from themi.calendars import MAIN, Can, Change, Draft, Event, EventNotFound
from themi.calendars.caldav import CalDavService
from themi.calendars.hub import on_calendar
from themi.storage.secrets import Secret
from themi_google.connectors.gcal import CalendarSync
from themi_google.connectors.gcal.service import GoogleCalendarService as Google
from themi_google.connectors.google import GoogleAccounts, GoogleOAuth
from themi_microsoft.graph import Graph
from themi_microsoft.outlook_calendar import OutlookCalendarService
from themi_microsoft.sign_in import MicrosoftAccounts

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


class CalDav(GoogleCalendarService):
    """Fastmail's calendars, over CalDAV. Themi's side is the same calls."""

    can = CalDavService.can

    def __init__(self, fake: FakeCalDav, account: LinkedAccount) -> None:
        self.dav = fake
        self.main = fake.main
        self.service = CalDavService(
            "fastmail", "Fastmail calendar", "Fastmail", lambda _: Secret("app-password"),
            fake.public(), start="https://caldav.fastmail.com/", domain="fastmail.com",
        )  # fmt: skip
        self.theirs: Any = self.service.open(account, HOME)

    @classmethod
    async def linked(cls, request: pytest.FixtureRequest) -> CalDav:
        fake = FakeCalDav()
        fake.address = ADDRESS
        fake.accounts[ADDRESS] = "app-password"
        return cls(fake, LinkedAccount(1, 1, "fastmail", ADDRESS, (), True, clock.now(),
                                       kind="password", uses={"calendar": True}))  # fmt: skip

    def has_calendar(self, name: str, *, read_only: bool = False) -> str:
        return self.dav.calendar(name, writable=not read_only)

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
        uid = title.lower().replace(" ", "-")
        lines = [f"UID:{uid}", f"SUMMARY:{title}", _line("DTSTART", starts), _line("DTEND", ends)]
        lines += [f"LOCATION:{place}"] if place else []
        lines += [f"DESCRIPTION:{notes}"] if notes else []
        lines += ["TRANSP:TRANSPARENT"] if free else []
        lines += ["CONFERENCE;VALUE=URI:https://meet.example/abc"] if call else []
        lines += [f"ORGANIZER:mailto:{ADDRESS}"] if guests else []
        lines += [f"ATTENDEE:mailto:{g}" for g in guests]
        if guests or declined:
            lines.append(f"ATTENDEE;PARTSTAT={'DECLINED' if declined else 'ACCEPTED'}:"
                         f"mailto:{ADDRESS}")  # fmt: skip
        lines += repeats
        lines += ["BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER:-PT10M", "DESCRIPTION:Soon",
                  "END:VALARM"]  # fmt: skip
        return self.dav.put(f"{uid}.ics", calendar_file(lines), calendar)

    def guests_of(self, event: str) -> list[str]:
        text = self.dav.text(event).replace("\r\n ", "")
        found = [line.split("mailto:")[1].strip() for line in text.splitlines()
                 if line.startswith("ATTENDEE")]  # fmt: skip
        return [g for g in found if g != ADDRESS]

    def moves_one_date(self, event: str, starts: datetime, to: datetime) -> None:
        text = self.dav.text(event)
        one = [
            f"UID:{event.removesuffix('.ics')}", "SUMMARY:Piano", _line("RECURRENCE-ID", starts),
            _line("DTSTART", to), _line("DTEND", to + HOUR),
        ]  # fmt: skip
        moved = "\r\n".join(["BEGIN:VEVENT", *one, "END:VEVENT", "END:VCALENDAR"])
        self.dav.put(event, text.replace("END:VCALENDAR", moved))

    def guests_told(self) -> int:
        raise AssertionError("it can't be told not to")

    def renames(self, event: str, title: str) -> None:
        lines = self.dav.text(event).splitlines()
        self.dav.put(event, "\r\n".join(
            f"SUMMARY:{title}" if line.startswith("SUMMARY:") else line for line in lines
        ))  # fmt: skip

    def loses_an_answer(self, doing: str) -> None:
        self.dav.lose = {"add": "PUT", "change": "PUT", "remove": "DELETE"}[doing]

    def breaks(self) -> None:
        self.dav.failing = {"REPORT": 1, "GET": 2}

    def refuses(self) -> None:
        self.dav.refusing = True


class Outlook(GoogleCalendarService):
    """Outlook, through the fake Microsoft. Themi's side is the same calls."""

    can = OutlookCalendarService.can

    def __init__(self, fake: FakeMicrosoft, account: LinkedAccount, graph: Graph) -> None:
        self.microsoft = fake
        self.kept = fake.state.calendars[ADDRESS]
        self.main = self.kept.main
        self.theirs: Any = OutlookCalendarService(graph).open(account, HOME)

    @classmethod
    async def linked(cls, request: pytest.FixtureRequest) -> Outlook:
        fake: FakeMicrosoft = request.getfixturevalue("fake_microsoft")
        family: SeededFamily = request.getfixturevalue("family")
        accounts = MicrosoftAccounts(family.store, fake.config())
        accounts.wanted.add("calendar")
        back = fake.consent(accounts.start_url(family.erin, MICROSOFT_BACK), ADDRESS)
        came = {k: v[0] for k, v in parse_qs(urlparse(back).query).items()}
        account, _ = await accounts.finish(family.erin, came["state"], came["code"], MICROSOFT_BACK)
        return cls(fake, account, Graph(accounts))

    def has_calendar(self, name: str, *, read_only: bool = False) -> str:
        return self.kept.add_calendar(name, writable=not read_only)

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
        return self.kept.add(
            title, starts, ends, calendar=calendar, place=place, notes=notes, guests=guests,
            by="sam@friends.example" if declined else "",
            response="declined" if declined else "organizer", free=free, call=call,
            repeats=repeats,
        )  # fmt: skip

    def guests_of(self, event: str) -> list[str]:
        return [a["emailAddress"]["address"] for a in self.kept.events[event]["attendees"]]

    def moves_one_date(self, event: str, starts: datetime, to: datetime) -> None:
        was = f"{starts.astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}"
        (one,) = [i for i in self.kept.dates_of(event)
                  if self.kept.events[i]["originalStart"] == was]  # fmt: skip
        start, end = ({"dateTime": f"{t.astimezone(UTC):%Y-%m-%dT%H:%M:%S}", "timeZone": "UTC"}
                      for t in (to, to + HOUR))  # fmt: skip
        self.kept.rewrite(one, type="exception", start=start, end=end)

    def guests_told(self) -> int:
        return self.kept.guests_told

    def renames(self, event: str, title: str) -> None:
        self.kept.rewrite(event, subject=title)

    def loses_an_answer(self, doing: str) -> None:
        self.kept.lose = {"add": "POST", "change": "PATCH", "remove": "DELETE"}[doing]

    def breaks(self) -> None:
        self.microsoft.state.fail_next = 3

    def refuses(self) -> None:
        self.microsoft.take_back(ADDRESS)


def _line(name: str, when: When) -> str:
    if isinstance(when, datetime):
        return f"{name};TZID={HOME}:{when.astimezone(HOME):%Y%m%dT%H%M%S}"
    return f"{name};VALUE=DATE:{when:%Y%m%d}"


def calendar_file(lines: Sequence[str]) -> str:
    return "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Theirs//EN", "BEGIN:VEVENT",
        "DTSTAMP:20261001T000000Z", *lines, "END:VEVENT", "END:VCALENDAR", "",
    ])  # fmt: skip


HOUR = timedelta(hours=1)

SERVICES: dict[str, Callable[[pytest.FixtureRequest], Any]] = {
    "caldav": CalDav.linked,
    "google": GoogleCalendarService.linked,
    "outlook": Outlook.linked,
}
