"""IN6b: an event moved between Google and another service: a copy, a check and a delete, and
only one without guests. The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.scenarios.harness import Scenario
from tests.scenarios.test_calendar_details import linked, local
from tests.scenarios.test_calendar_events import dentist, say
from tests.scenarios.test_calendar_two_services import Work, work
from tests.scenarios.test_triage import ERIN
from themi.calendars import Can
from themi.core import keys
from themi_google.calendar_moves import CalendarMoves, Moved, Where
from themi_google.keys import calendar_moves

__all__ = ["linked", "work"]  # fixtures, shared with the other calendar scenarios


@pytest.fixture
def both(scenario: Scenario, work: Work) -> Work:
    """Erin's Google calendar and her work one, both written to."""
    work.can = Can(write=True)
    return work


def moves(scenario: Scenario) -> CalendarMoves:
    return scenario.app.services.get(calendar_moves)


async def picnic(scenario: Scenario, fake: FakeGcal, **more: Any) -> str:
    event = fake.add_event(
        ERIN, local(12, day=27), local(13, day=27), summary="Picnic", location="The park",
        description="Bring a blanket", **more,
    )  # fmt: skip
    await scenario.run_periodic("calendar.busy")
    return event


def there(scenario: Scenario, event: str) -> Where:
    erin = scenario.member("Erin")
    return next(w for w in moves(scenario).where_to(erin.id, "primary", event) if w.service)


async def to_work(scenario: Scenario, event: str, part: str = "one") -> Moved | None:
    erin = scenario.member("Erin")
    to = there(scenario, event).key
    return await moves(scenario).move(erin.id, "primary", event, to, part, erin)


def titles(work: Work) -> list[str]:
    return [e.title for e in work.events.values()]


async def test_an_event_moves_to_another_service_and_back(
    scenario: Scenario, linked: FakeGcal, both: Work
) -> None:
    event = await picnic(scenario, linked)
    where = there(scenario, event)
    assert where.crosses and where.service == "Work" and not where.here
    moved = await to_work(scenario, event)
    assert moved is not None and moved.part == "one"
    (copy,) = both.events.values()
    assert (copy.title, copy.place, copy.notes) == ("Picnic", "The park", "Bring a blanket")
    assert not linked.live(ERIN, "primary")
    # it isn't Themi's event, only moved by Themi
    assert not scenario.app.db.query("SELECT * FROM calendar_written")
    back = await moves(scenario).undo(moved.id, scenario.member("Erin"))
    assert back is not None and back.undone and back.from_event == event
    assert not both.events
    assert [e["summary"] for e in linked.live(ERIN, "primary")] == ["Picnic"]


async def test_one_with_guests_stays(scenario: Scenario, linked: FakeGcal, both: Work) -> None:
    guests = [{"email": ERIN, "self": True}, {"email": "ana@friends.example"}]
    event = await picnic(scenario, linked, attendees=guests)
    assert await to_work(scenario, event) is None
    assert not both.events and len(linked.live(ERIN, "primary")) == 1


async def test_a_delete_thats_refused_takes_the_copy_back(
    scenario: Scenario, linked: FakeGcal, both: Work
) -> None:
    event = await picnic(scenario, linked)
    linked.fail("delete", 500)
    assert await to_work(scenario, event) is None
    assert not both.events and len(linked.live(ERIN, "primary")) == 1


async def test_a_move_stopped_halfway_leaves_one_event_after_another_try(
    scenario: Scenario, linked: FakeGcal, both: Work
) -> None:
    event = await picnic(scenario, linked)
    both.lose_answers = 1  # the copy is there, but Themi never hears so
    assert await to_work(scenario, event) is None
    assert len(linked.live(ERIN, "primary")) == 1  # nothing's lost
    assert await to_work(scenario, event) is not None
    assert titles(both) == ["Picnic"] and not linked.live(ERIN, "primary")


async def test_a_delete_that_worked_without_an_answer_keeps_the_copy(
    scenario: Scenario, linked: FakeGcal, both: Work
) -> None:
    lunch = both.has("Lunch", local(12, day=28), local(13, day=28))
    await scenario.run_periodic("calendar.busy")
    erin = scenario.member("Erin")
    account = scenario.app.db.scalar("SELECT id FROM linked_accounts WHERE provider = 'work'")
    calendar = scenario.app.db.scalar(
        "SELECT calendar_id FROM calendar_entries WHERE title = 'Lunch'"
    )
    both.keeps = "lost"
    kept = f"{account}:{lunch}"
    moved = await moves(scenario).move(erin.id, calendar, kept, ERIN, "one", erin)
    assert moved is not None and not both.events
    assert [e["summary"] for e in linked.live(ERIN, "primary")] == ["Lunch"]


async def test_only_this_date_of_a_repeating_one_goes(
    scenario: Scenario, linked: FakeGcal, both: Work
) -> None:
    lunch = both.has("Lunch", local(12, day=28), local(13, day=28))
    both.events[lunch] = replace(both.events[lunch], repeats=True)
    await scenario.run_periodic("calendar.busy")
    erin = scenario.member("Erin")
    row = scenario.app.db.one("SELECT * FROM calendar_entries WHERE title = 'Lunch'")
    assert row is not None
    where = (erin.id, row["calendar_id"], row["event_id"], ERIN)
    assert await moves(scenario).move(*where, "following", erin) is None
    assert both.events
    moved = await moves(scenario).move(*where, "this", erin)
    assert moved is not None and moved.part == "this" and not both.events


async def test_an_event_themi_made_stays_themis(scenario: Scenario, both: Work) -> None:
    await say(scenario, "Put the dentist on my calendar Tuesday at 3", "add_calendar_event",
              dentist())  # fmt: skip
    db = scenario.app.db
    made = db.one("SELECT * FROM themi_events")
    assert made is not None and made["calendar_id"] == "primary"
    await scenario.run_periodic("calendar.busy")
    assert await to_work(scenario, made["event_id"]) is not None
    (event_id,) = both.events
    account = db.scalar("SELECT id FROM linked_accounts WHERE provider = 'work'")
    kept = f"{account}:{event_id}"
    assert db.scalar("SELECT event_id FROM themi_events") == kept
    row = db.one("SELECT * FROM calendar_written")
    assert row is not None
    assert (row["what_for"], row["state"], row["event_id"]) == ("event:1", "on", kept)
    await say(
        scenario, "Cancel the dentist", "delete_calendar_event",
        {"event": "dentist", "on": "", "calendar": ""},
    )  # fmt: skip
    assert not both.events


async def test_the_households_calendar_at_another_service(scenario: Scenario, both: Work) -> None:
    """Without a way to make one, it's the calendar of that name, or a reason why not."""
    services, db = scenario.app.services, scenario.app.db
    shared = services.get(keys.household_calendar)
    account = db.scalar("SELECT id FROM linked_accounts WHERE provider = 'work'")
    owner = db.scalar("SELECT member_id FROM linked_accounts WHERE id = ?", (account,))
    db.execute("UPDATE members SET role = 'admin' WHERE id = ?", (owner,))
    shared.choose(account, "Chores")
    with pytest.raises(Exception, match='one called "Chores"'):
        await shared.target()
    shared.choose(account, "Work")
    target = await shared.target()
    assert (target.account.id, target.calendar_id) == (account, "cal-1")
