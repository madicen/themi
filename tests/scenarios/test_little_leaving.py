"""KL5: leave times with her. Wednesday 21 October 2026 in Los Angeles; Smile Dental 35
minutes from home, Erin's getting ready 15 minutes."""

from __future__ import annotations

from tests.fakes.gcal_api import FakeGcal
from tests.fixtures.family import adults
from tests.scenarios.harness import Scenario
from tests.scenarios.test_baby import BORN
from tests.scenarios.test_travel import PACIFIC, at, local
from tests.scenarios.test_travel import ready as ready
from tests.scenarios.test_triage import ERIN
from tests.scenarios.test_walk_in import travel
from themi import clock
from themi.accounts import Child
from themi.core import keys
from themi_home.little import LittleSettings
from themi_home.little_ready import minutes_by_age


def allie_little(scenario: Scenario) -> Child:
    erin = scenario.member("Erin")
    allie = scenario.app.store.create_child(
        erin, "Alex", BORN, nickname="Allie", pronouns="she", guardians=adults(scenario.app.store)
    )
    scenario.app.services.get(keys.children).turn_on(erin, allie.id, "little")
    return allie


async def test_an_event_with_her_starts_getting_ready_earlier(
    scenario: Scenario, ready: FakeGcal
) -> None:
    allie_little(scenario)  # two months old here: 10 minutes by her age
    ready.add_event(ERIN, local(15), local(16), summary="Allie's checkup", location="Smile Dental")
    assert await at(scenario, 13, 54) == []  # leave 2:25; her 10 and Erin's 15 from 2:00
    said = await at(scenario, 14, 0)
    assert said == [
        '"Allie\'s checkup" at 3 pm, about 35 min with traffic: leave around 2:25 pm '
        "(2:15 pm to start shoes)."
    ]
    (leaving,) = travel(scenario).leavings(clock.now())
    assert leaving.ready_from.astimezone(PACIFIC).strftime("%H:%M") == "14:00"


async def test_an_event_without_her_is_unchanged(scenario: Scenario, ready: FakeGcal) -> None:
    allie_little(scenario)
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    assert await at(scenario, 14, 0) == []
    assert await at(scenario, 14, 10) == [
        '"Dentist" at 3 pm, about 35 min with traffic: leave around 2:25 pm.'
    ]


async def test_her_events_and_their_own_minutes(scenario: Scenario, ready: FakeGcal) -> None:
    allie_little(scenario)
    scenario.app.store.save_household(
        scenario.member("Erin"), LittleSettings, ready_minutes=20, her_events=("swim",)
    )
    ready.add_event(ERIN, local(15), local(16), summary="Swim lesson", location="Smile Dental")
    assert await at(scenario, 13, 44) == []  # 2:25 less 35: from 1:50, up to 5 early
    assert await at(scenario, 13, 45) == [
        '"Swim lesson" at 3 pm, about 35 min with traffic: leave around 2:25 pm '
        "(2:05 pm to start shoes)."
    ]


def test_minutes_by_her_age() -> None:
    assert [minutes_by_age(m) for m in (12, 30, 40, 50)] == [10, 10, 8, 5]
