"""RS3 onwards: a stop on the way to an event (the Themi Route Stops Plan).

Wednesday 21 October 2026 in Los Angeles; the dentist at 3 pm, 35 minutes from home.
"""

from __future__ import annotations

from datetime import datetime

from tests.fakes.gcal_api import FakeGcal
from tests.scenarios.harness import Scenario
from tests.scenarios.test_travel import PACIFIC, ready  # noqa: F401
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
