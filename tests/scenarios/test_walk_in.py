"""PW1 onwards: parking, the walk in and time to settle, after the drive (the Themi Parking and
Walk-in Plan).

Wednesday 21 October 2026 in Los Angeles; the dentist at 3 pm, 35 minutes from home.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import httpx
import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.travel import FakeTravel
from tests.scenarios.harness import Scenario
from tests.scenarios.test_travel import PACIFIC, at, local, tool_result
from tests.scenarios.test_travel import ready as ready
from tests.scenarios.test_triage import ERIN, link
from themi import clock
from themi.core import keys
from themi_google.travel import TravelHeadsUps, TravelPreferences, WalkIn

HUSBAND = "husband@gmail.com"


def travel(scenario: Scenario) -> TravelHeadsUps:
    found = scenario.app.services.maybe(keys.travel)
    assert isinstance(found, TravelHeadsUps)
    return found


def settle(scenario: Scenario, name: str, minutes: int) -> None:
    member = scenario.member(name)
    scenario.app.store.save_preferences(
        member, member.id, TravelPreferences, arrive_settle_minutes=minutes
    )


@pytest.fixture
async def shared(
    scenario: Scenario,
    ready: FakeGcal,
    fake_google: FakeGoogle,
    site: httpx.AsyncClient,
) -> str:
    """Both of them linked, both reading the family calendar (and their own)."""
    await link(scenario, site, fake_google, "Husband", HUSBAND)
    cid = ready.add_calendar(ERIN, "Madicen Family")
    ready._box(HUSBAND)[cid] = ready._box(ERIN)[cid]  # one calendar, shared
    db = scenario.app.db
    for name in ("Erin", "Husband"):
        account = db.scalar(
            "SELECT id FROM linked_accounts WHERE member_id = ?", (scenario.member(name).id,)
        )
        for calendar_id, label in (("primary", "primary"), (cid, "Madicen Family")):
            db.execute(
                "INSERT INTO member_calendars (account_id, calendar_id, name) VALUES (?, ?, ?)",
                (account, calendar_id, label),
            )
    account = db.scalar(
        "SELECT id FROM linked_accounts WHERE member_id = ?", (scenario.member("Erin").id,)
    )
    db.execute(
        "INSERT INTO calendars (account_id, name, calendar_id) VALUES (?, 'Madicen Family', ?)",
        (account, cid),
    )
    return cid


def sent_to(scenario: Scenario, name: str) -> list[str]:
    member = scenario.member(name)
    rows = scenario.app.db.query(
        "SELECT text FROM outbox WHERE kind = 'travel' AND member_id = ? ORDER BY id",
        (member.id,),
    )
    return [r["text"] for r in rows]


# ----- PW1: one walk-in for every leave time ----------------------------------------------


async def test_her_time_to_settle_moves_a_family_events_leave_time_for_both(
    scenario: Scenario, ready: FakeGcal, shared: str
) -> None:
    settle(scenario, "Erin", 5)
    ready.add_event(
        ERIN, local(15), local(16), summary="Dentist", location="Smile Dental", calendar=shared
    )
    await at(scenario, 13, 59)  # leave 2:20 (35 + 5), getting ready from 2:05, up to 5 early
    said = "Dentist at 3 pm, about 35 min with traffic, plus 5 to settle in: leave around 2:20 pm."
    assert sent_to(scenario, "Erin") == [] and sent_to(scenario, "Husband") == []
    await at(scenario, 14)
    assert sent_to(scenario, "Erin") == [said]
    assert sent_to(scenario, "Husband") == [said]
    (leaving,) = travel(scenario).leavings(clock.now())
    assert leaving.leave_by == datetime(2026, 10, 21, 14, 20, tzinfo=PACIFIC)
    assert leaving.walk_minutes == 5 and set(leaving.names) == {"Erin", "Husband"}


async def test_a_personal_event_uses_its_persons_own(
    scenario: Scenario, ready: FakeGcal, shared: str
) -> None:
    settle(scenario, "Husband", 10)
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    assert await at(scenario, 14, 10) == [
        "Dentist at 3 pm, about 35 min with traffic: leave around 2:25 pm."
    ]  # his 10 minutes aren't hers


async def test_the_largest_of_the_two_on_a_family_event(
    scenario: Scenario, ready: FakeGcal, shared: str
) -> None:
    settle(scenario, "Erin", 5)
    settle(scenario, "Husband", 8)
    ready.add_event(
        ERIN, local(15), local(16), summary="Dentist", location="Smile Dental", calendar=shared
    )
    await at(scenario, 14)
    assert sent_to(scenario, "Erin") == [
        "Dentist at 3 pm, about 35 min with traffic, plus 8 to settle in: leave around 2:17 pm."
    ]


async def test_none_adds_no_words_and_drive_time_gives_the_breakdown(
    scenario: Scenario, ready: FakeGcal
) -> None:
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    settle(scenario, "Erin", 5)
    clock.advance(datetime(2026, 10, 21, 12, tzinfo=PACIFIC) - clock.now())
    await scenario.run_periodic("calendar.busy")
    scenario.primary.queue_tool_call("drive_time", {"event": "Dentist", "address": "", "from": ""})
    scenario.primary.queue_text("OK.")
    replies = await scenario.say("Erin", "When do we leave for the dentist?")
    assert replies[0].startswith(
        "Dentist at 3 pm: about 35 min with traffic, plus 5 to settle in. Leave around 2:20 pm;"
        " start getting ready around 2:05 pm."
    )
    assert "with traffic, 5 to settle: leave around 2:20 pm" in tool_result(scenario)


async def test_when_the_heads_up_comes_moves_with_it(scenario: Scenario, ready: FakeGcal) -> None:
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await scenario.run_periodic("calendar.busy")
    settle(scenario, "Erin", 5)
    hub = travel(scenario)
    when = await hub.heads_up_at(scenario.member("Erin"), "dentist", clock.now().date())
    assert when == datetime(2026, 10, 21, 14, 5, tzinfo=PACIFIC)


async def test_the_day_cards_lead_covers_it(scenario: Scenario, ready: FakeGcal) -> None:
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await at(scenario, 14, 10)  # the place is on the map now
    hub = travel(scenario)
    erin = scenario.member("Erin")
    reader = scenario.app.services.maybe(keys.calendars)
    assert reader is not None
    (entry,) = [
        e for e in reader.entries(erin, clock.now(), clock.now() + timedelta(hours=3))
        if e.title == "Dentist"
    ]  # fmt: skip
    drive = hub.rough_drive(erin, entry)
    assert drive is not None and hub.rough_lead(erin, entry) == drive
    settle(scenario, "Erin", 5)
    assert hub.rough_lead(erin, entry) == drive + 5


def test_the_words() -> None:
    assert WalkIn().words == "" and WalkIn().detail() == ""
    assert WalkIn(settle=5).words == ", plus 5 to settle in"
    assert WalkIn(place=6).words == ", plus 6 to park and get in"
    assert WalkIn(place=6, settle=5).words == ", plus 11 to park, get in and settle"
    assert WalkIn(place=6, settle=5).detail() == ", 6 to park and walk in, 5 to settle"


async def test_setting_it_in_chat(scenario: Scenario, ready: FakeGcal) -> None:
    scenario.primary.queue_tool_call("set_time_to_settle", {"minutes": 5})
    scenario.primary.queue_text("Done.")
    await scenario.say("Erin", "I like 5 minutes to settle in when I get somewhere")
    erin = scenario.member("Erin")
    prefs = scenario.app.store.preferences(erin.id, TravelPreferences)
    assert prefs.arrive_settle_minutes == 5
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    assert await at(scenario, 14, 5) == [
        "Dentist at 3 pm, about 35 min with traffic, plus 5 to settle in: leave around 2:20 pm."
    ]
