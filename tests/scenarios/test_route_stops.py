"""RS3 onwards: a stop on the way to an event (the Themi Route Stops Plan).

Wednesday 21 October 2026 in Los Angeles; the dentist at 3 pm, 35 minutes from home.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.travel import FakeTravel
from tests.scenarios.harness import Scenario
from tests.scenarios.test_travel import HOME, PACIFIC, at, local, ready  # noqa: F401
from tests.scenarios.test_triage import ERIN
from themi import clock
from themi.accounts import SYSTEM
from themi.connectors.travel import Place
from themi.core import keys
from themi.core.calendar_view import Entry
from themi_google.route_stops import KeptStop, RouteStopSettings, StopPrefs
from themi_google.travel import TravelHeadsUps, TravelPreferences

SHELL = KeptStop("gas", "Shell", "400 Oak St, Springfield", Place(37.705, -122.405), 10)


def travel(scenario: Scenario) -> TravelHeadsUps:
    found = scenario.app.services.maybe(keys.travel)
    assert isinstance(found, TravelHeadsUps)
    return found


def dentist(scenario: Scenario, name: str = "Erin", calendar: str = "primary") -> Entry:
    return Entry(
        member_id=scenario.member(name).id, title="Dentist", location="Smile Dental",
        starts_at=datetime(2026, 10, 21, 15, tzinfo=PACIFIC),
        ends_at=datetime(2026, 10, 21, 16, tzinfo=PACIFIC),
        all_day=False, video=False, source=None, calendar_id=calendar, event_id="dentist-1",
    )  # fmt: skip


def family_calendar(scenario: Scenario) -> str:
    db = scenario.app.db
    account = db.scalar(
        "SELECT id FROM linked_accounts WHERE member_id = ?", (scenario.member("Erin").id,)
    )
    db.execute(
        "INSERT INTO calendars (account_id, name, calendar_id) VALUES (?, 'Madicen Family', ?)",
        (account, "family@group"),
    )
    return "family@group"


async def test_a_personal_events_stop_is_its_persons(scenario: Scenario, ready: FakeGcal) -> None:
    hub = travel(scenario)
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    hub.save_stop(erin, dentist(scenario), SHELL)
    assert hub.kept_stop(erin, dentist(scenario)) == SHELL
    assert hub.kept_stop(husband, dentist(scenario, "Husband")) is None
    hub.save_stop(erin, dentist(scenario), None)
    assert hub.kept_stop(erin, dentist(scenario)) is None


async def test_a_family_events_stop_is_everyones(scenario: Scenario, ready: FakeGcal) -> None:
    hub = travel(scenario)
    cal = family_calendar(scenario)
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    hub.save_stop(erin, dentist(scenario, calendar=cal), SHELL)
    assert hub.kept_stop(husband, dentist(scenario, "Husband", cal)) == SHELL
    hub.save_stop(husband, dentist(scenario, "Husband", cal), None)  # "skip the gas"
    assert hub.kept_stop(erin, dentist(scenario, calendar=cal)) is None


async def test_the_stop_keeps_what_they_said_for_the_event(
    scenario: Scenario, ready: FakeGcal
) -> None:
    hub = travel(scenario)
    erin = scenario.member("Erin")
    hub._save_plan(erin, dentist(scenario), early=10)
    hub.save_stop(erin, dentist(scenario), SHELL)
    hub._save_plan(erin, dentist(scenario), origin="")
    assert hub._plan(erin, dentist(scenario)) == ("", 10)
    assert hub.kept_stop(erin, dentist(scenario)) == SHELL


async def test_whose_settings_an_event_uses(scenario: Scenario, ready: FakeGcal) -> None:
    hub = travel(scenario)
    cal = family_calendar(scenario)
    erin = scenario.member("Erin")
    scenario.app.store.save_household(
        SYSTEM, RouteStopSettings, gas_brands_preferred=("Costco",), minutes_at_the_pump=12
    )
    scenario.app.store.save_preferences(
        erin, erin.id, TravelPreferences, gas_brands_preferred=("Shell",)
    )
    assert hub.stop_prefs(erin, dentist(scenario)) == StopPrefs(("Shell",), (), 12)
    assert hub.stop_prefs(erin, dentist(scenario, calendar=cal)) == StopPrefs(("Costco",), (), 12)


# ----- RS4: timing through the stop ------------------------------------------------------


@pytest.fixture
def gas(scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel) -> FakeGcal:
    """The dentist at 3 on Erin's calendar; the Shell on Oak 4 min from home, 33 from there."""
    fake_travel.place("Shell", SHELL.place.lat, SHELL.place.lon)
    fake_travel.leg(HOME, "Shell", 4)
    fake_travel.leg("Shell", "Smile Dental", 33)
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    return ready


async def keep_shell(scenario: Scenario) -> None:
    await scenario.run_periodic("calendar.busy")
    hub = travel(scenario)
    erin = scenario.member("Erin")
    (entry,) = [e for e in hub_entries(scenario) if e.title == "Dentist"]
    hub.save_stop(erin, entry, SHELL)


def hub_entries(scenario: Scenario) -> list[Entry]:
    reader = scenario.app.services.maybe(keys.calendars)
    assert reader is not None
    start = datetime(2026, 10, 21, tzinfo=PACIFIC)
    return list(reader.entries(scenario.member("Erin"), start, start.replace(hour=23)))


async def test_the_heads_up_comes_earlier_and_names_the_stop(
    scenario: Scenario, gas: FakeGcal
) -> None:
    await keep_shell(scenario)
    assert await at(scenario, 13, 50) == []  # getting ready from 1:58 (up to 5 min early)
    assert await at(scenario, 13, 55) == [
        "Dentist at 3 pm, about 37 min with traffic plus gas at the Shell on Oak St: leave "
        "around 2:13 pm."
    ]
    row = scenario.app.db.one("SELECT * FROM travel_headsups")
    assert row is not None
    assert (row["stop_name"], row["stop_minutes"], row["drive_minutes"]) == ("Shell, Oak St", 10, 37)


async def test_a_stop_added_after_the_heads_up_sends_a_new_one(
    scenario: Scenario, gas: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.minutes = 35
    assert (await at(scenario, 14, 6))[-1].endswith("leave around 2:25 pm.")
    await keep_shell(scenario)
    texts = await at(scenario, 14, 7)
    assert len(texts) == 2
    assert texts[-1] == (
        "Dentist at 3 pm, about 37 min with traffic plus gas at the Shell on Oak St: leave "
        "around 2:13 pm, so start getting ready now."
    )


async def test_a_failed_route_through_the_stop_is_an_estimate(
    scenario: Scenario, gas: FakeGcal, fake_travel: FakeTravel
) -> None:
    await keep_shell(scenario)
    fake_travel.fail("route", 500, times=5)
    texts = await at(scenario, 14, 20)
    assert "(a rough guess, without traffic) plus gas at the Shell on Oak St" in texts[-1]


async def test_drive_time_says_the_stop(scenario: Scenario, gas: FakeGcal) -> None:
    await keep_shell(scenario)
    clock.advance(datetime(2026, 10, 21, 12, tzinfo=PACIFIC) - clock.now())
    scenario.primary.queue_tool_call("drive_time", {"event": "Dentist", "address": "", "from": ""})
    scenario.primary.queue_text("OK.")
    replies = await scenario.say("Erin", "When do we leave for the dentist?")
    assert replies[0].startswith(
        "Dentist at 3 pm: about 37 min with traffic plus gas at the Shell on Oak St. Leave "
        "around 2:13 pm; start getting ready around 1:58 pm."
    )


async def test_skipping_the_stop_again_sends_the_direct_drive(
    scenario: Scenario, gas: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.minutes = 35
    await at(scenario, 14, 6)
    await keep_shell(scenario)
    await at(scenario, 14, 7)
    (entry,) = [e for e in hub_entries(scenario) if e.title == "Dentist"]
    travel(scenario).save_stop(scenario.member("Erin"), entry, None)
    texts = await at(scenario, 14, 8)
    assert len(texts) == 3 and texts[-1].endswith("leave around 2:25 pm.")
