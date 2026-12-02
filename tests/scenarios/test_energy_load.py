"""EM5: the road and the calendar as load. Driving to the dentist and back takes a little off
Erin's read; a day with three places in it leaves the evening lower; a trip is the away
state. Wednesday 21 October 2026 in Los Angeles; the dentist at 3 pm, 35 minutes away."""

from __future__ import annotations

from datetime import datetime

from tests.fakes.gcal_api import FakeGcal
from tests.scenarios.harness import Scenario
from tests.scenarios.test_travel import PACIFIC, at, local
from tests.scenarios.test_travel import ready as ready
from tests.scenarios.test_triage import ERIN
from themi import clock
from themi.energy.model import EnergyModel
from themi_google.travel import DRIVE_LOAD, PLACES_LOAD

__all__ = ["ready"]


def why(scenario: Scenario, hour: int, minute: int = 0) -> list[str]:
    energy = scenario.app.services.energy
    assert isinstance(energy, EnergyModel)
    moment = datetime(2026, 10, 21, hour, minute, tzinfo=PACIFIC)
    loads = energy.loads_between(scenario.member("Erin"), moment, moment.replace(second=1))
    return sorted(x.why for x in loads if x.covers(moment))


async def test_driving_there_and_back(scenario: Scenario, ready: FakeGcal) -> None:
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await at(scenario, 14, 10)  # the heads-up: leave around 2:25
    assert why(scenario, 14, 10) == []
    assert why(scenario, 14, 40) == ["driving there"]
    assert why(scenario, 15, 30) == []
    assert why(scenario, 16, 20) == ["driving home"]
    assert why(scenario, 16, 40) == []
    assert DRIVE_LOAD == 6


async def test_three_places_in_a_day_leave_the_evening_lower(
    scenario: Scenario, ready: FakeGcal
) -> None:
    for hour, place in ((10, "Smile Dental"), (12, "Next door"), (15, "Smile Dental")):
        ready.add_event(ERIN, local(hour), local(hour + 1), summary="Out", location=place)
    await at(scenario, 9)
    assert "a day out and about" in why(scenario, 17)
    assert "a day out and about" not in why(scenario, 19, 30)
    assert PLACES_LOAD == 6


async def test_a_trip_is_the_away_state(scenario: Scenario, ready: FakeGcal) -> None:
    ready.add_event(
        ERIN, "2026-10-21", "2026-10-23", all_day=True, summary="Trip", location="Smile Dental"
    )
    await at(scenario, 10)
    row = scenario.app.db.one("SELECT kind, until FROM energy_states WHERE member_id = 1")
    assert row is not None and row["kind"] == "away"
    clock.freeze(datetime(2026, 10, 23, 1, tzinfo=PACIFIC))
    energy = scenario.app.services.energy
    assert isinstance(energy, EnergyModel)
    assert energy.states_at(scenario.member("Erin")) == []
