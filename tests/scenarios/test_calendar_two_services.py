"""IN5: a person's calendars at two services: the same event on both is one event, and one
service that doesn't answer leaves the other alone. The clock starts Wednesday 21 October 2026,
9 am."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.scenarios.harness import Scenario
from tests.scenarios.test_calendar_details import linked, local, prompt_for, read
from tests.scenarios.test_triage import ERIN
from themi.accounts import LinkedAccount
from themi.calendars import (
    Calendar,
    Can,
    Change,
    ChangedMeanwhile,
    Draft,
    Event,
    EventNotFound,
    NotAnswering,
)
from themi.calendars.event import make
from themi.core import keys
from themi.storage.secrets import Secret

__all__ = ["linked"]  # the fixture, shared with the other calendar scenarios

UID = "meeting-1@work.example"


class Work:
    """Another service. It picks its events' ids, which mean nothing outside it, and tells
    their guests of every change. Themi can only read it, until a test says `can` write."""

    name = "work"
    title = "Work calendar"
    company = "Work"

    def __init__(self) -> None:
        self.can = Can()
        self.events: dict[str, Event] = {}
        self.keys: dict[str, str] = {}  # Themi's key -> the id it got here
        self.down = False
        self.lose_answers = 0
        self.keeps = ""  # an event it won't delete: "refused", or "lost" (deleted, no answer)
        self.meanwhile: list[Callable[[], None]] = []  # before the next changes arrive

    def allowed(self, account: LinkedAccount) -> bool:
        return True

    def plans(self, account: LinkedAccount) -> bool:
        return True

    def open(self, account: LinkedAccount, tz: ZoneInfo) -> Work:
        return self

    def has(self, title: str, start: str, end: str, **more: Any) -> str:
        tz = ZoneInfo("America/Los_Angeles")
        event_id = f"e{len(self.events) + 1}"
        starts, ends = datetime.fromisoformat(start), datetime.fromisoformat(end)
        self.events[event_id] = make(event_id, title, starts, ends, tz, version="1", **more)
        return event_id

    async def calendars(self) -> list[Calendar]:
        access = "owner" if self.can.write else "reader"
        return [Calendar("cal-1", "Work", access, main=True)]

    async def read(self, calendar_id: str, starts: datetime, ends: datetime) -> list[Event]:
        if self.down:
            raise NotAnswering("down")
        return [e for e in self.events.values() if e.starts < ends and e.ends > starts]

    async def get(self, calendar_id: str, event_id: str) -> Event:
        if event_id not in self.events:
            raise EventNotFound(event_id)
        return self.events[event_id]

    async def add(
        self, calendar_id: str, key: str, event: Draft, known_id: str = ""
    ) -> tuple[str, str]:
        assert isinstance(event.starts, datetime) and isinstance(event.ends, datetime)
        event_id = known_id or self.keys.get(key, "")
        if event_id not in self.events:
            start, end = event.starts.isoformat(), event.ends.isoformat()
            event_id = self.keys[key] = self.has(
                event.title, start, end, mark=event.mark, place=event.place, notes=event.notes,
                description=event.notes, free=event.free,
            )  # fmt: skip
        if self.lose_answers:
            self.lose_answers -= 1
            raise NotAnswering("lost")
        return event_id, f"{event_id}@work.example"

    async def change(self, calendar_id: str, event: Event, change: Change) -> None:
        if self.meanwhile:
            self.meanwhile.pop(0)()
        now = self.events[event.id]
        if now.version != event.version:
            raise ChangedMeanwhile(event.id)
        starts, ends = change.times or (now.starts, now.ends)
        assert isinstance(starts, datetime) and isinstance(ends, datetime)
        self.events[event.id] = replace(
            now,
            title=change.title or now.title,
            starts=starts,
            ends=ends,
            version=now.version + "+",
        )

    def renames(self, event_id: str, title: str) -> None:
        now = self.events[event_id]
        self.events[event_id] = replace(now, title=title, version=now.version + "*")

    async def remove(self, calendar_id: str, event_id: str) -> None:
        if self.keeps == "refused":
            raise NotAnswering("refused")
        self.events.pop(event_id, None)
        if self.keeps == "lost":
            raise NotAnswering("lost")

    async def move(self, calendar_id: str, event_id: str, to: str) -> str:
        raise NotImplementedError

    async def make_calendar(self, name: str) -> str:
        raise NotImplementedError


@pytest.fixture
def work(scenario: Scenario, linked: FakeGcal) -> Work:
    service = Work()
    scenario.app.services.get(keys.calendar_hub).register(service)
    erin = scenario.member("Erin")
    scenario.app.store.add_linked_account(
        erin, erin.id, "work", "erin@work.example", Secret("x"), uses=("calendar",)
    )
    return service


def shown(scenario: Scenario) -> list[tuple[str, str]]:
    return [
        (str(r["title"]), str(r["event_id"]))
        for r in scenario.app.db.query(
            "SELECT title, event_id FROM calendar_entries WHERE second = 0 ORDER BY starts_at, id"
        )
    ]


async def test_one_meeting_at_two_services_is_one_event(
    scenario: Scenario, linked: FakeGcal, work: Work
) -> None:
    google = linked.add_event(ERIN, local(10), local(11), summary="Planning", iCalUID=UID)
    work.has("Planning", local(10), local(11), uid=UID)
    work.has("Stand-up", local(12), local(13), uid="other@work.example")
    await read(scenario)
    work_id = scenario.app.db.scalar("SELECT id FROM linked_accounts WHERE provider = 'work'")
    # Google's is the one Themi can write to; the other service's ids say whose they are
    assert shown(scenario) == [("Planning", google), ("Stand-up", f"{work_id}:e2")]
    assert (await prompt_for(scenario, "Erin")).count("Planning") == 1
    # and its hour counts once
    erin, reader = scenario.member("Erin"), scenario.app.services.get(keys.calendars)
    day = datetime.fromisoformat(local(0))
    assert len(reader.blocks(erin, day, day.replace(day=22))) == 2


async def test_only_the_date_both_have_is_one_event(
    scenario: Scenario, linked: FakeGcal, work: Work
) -> None:
    """A series on both: the dates match one by one, however each service writes them."""
    linked.add_event(
        ERIN, local(10), local(11), summary="Weekly", iCalUID=UID,
        recurrence=["RRULE:FREQ=DAILY;COUNT=2"],
    )  # fmt: skip
    first = datetime.fromisoformat(local(10)).astimezone(ZoneInfo("Europe/London"))
    work.has("Weekly", local(10), local(11), uid=UID, occurs=first)
    work.has("Weekly, moved", local(15, day=23), local(16, day=23), uid=UID,
             occurs=first.replace(day=23))  # fmt: skip
    await read(scenario)
    assert [t for t, _ in shown(scenario)] == ["Weekly", "Weekly", "Weekly, moved"]


async def test_two_google_calendars_and_events_with_no_uid_stay_as_they_are(
    scenario: Scenario, linked: FakeGcal, work: Work
) -> None:
    ours = linked.add_calendar(ERIN, "Ours")
    reader = scenario.app.services.get(keys.calendars)
    account = scenario.app.store.linked_accounts(scenario.member("Erin").id)[0]
    reader.choose(account.id, [("primary", "primary"), (ours, "Ours")])
    linked.add_event(ERIN, local(10), local(11), summary="Lunch", iCalUID=UID)
    linked.add_event(ERIN, local(10), local(11), summary="Lunch", iCalUID=UID, calendar=ours)
    work.has("Lunch", local(10), local(11))
    await read(scenario)
    assert [t for t, _ in shown(scenario)] == ["Lunch"] * 3


async def test_a_service_thats_down_keeps_its_last_read(
    scenario: Scenario, linked: FakeGcal, work: Work
) -> None:
    linked.add_event(ERIN, local(10), local(11), summary="Dentist")
    work.has("Planning", local(12), local(13), uid=UID)
    await read(scenario)
    work.down = True
    linked.add_event(ERIN, local(14), local(15), summary="Piano", iCalUID="p@x")
    linked.add_event(ERIN, local(12), local(13), summary="Planning", iCalUID=UID)
    await read(scenario)
    assert [t for t, _ in shown(scenario)] == ["Dentist", "Planning", "Piano"]
    # a month the wall asks for is read straight from them, with the same rules
    work.down = False
    erin, reader = scenario.member("Erin"), scenario.app.services.get(keys.calendars)
    start = datetime.fromisoformat(local(1, day=1)).replace(year=2027, month=1)
    (planning,) = work.events
    work.events[planning] = replace(work.events[planning], starts=start, ends=start.replace(hour=3))
    linked.add_event(ERIN, start.isoformat(), start.replace(hour=3).isoformat(),
                     summary="Planning", iCalUID=UID)  # fmt: skip
    month = await reader.entries_between(erin, start.replace(hour=0), start.replace(day=30))
    assert [e.title for e in month] == ["Planning"]


async def test_reading_needs_no_google(scenario: Scenario, linked: FakeGcal, work: Work) -> None:
    """The reader asks for a calendar service, never for Google."""
    from themi.config import available_modules
    from themi.modules.hubs import services

    known = available_modules()
    assert known["calendar_busy"].requires == ("calendars",)
    assert services("calendars", known) == [
        "google_calendar",
        "caldav",
        "calendar_links",
        "outlook_calendar",
    ]
