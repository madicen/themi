"""KS7: her activities. Wednesday 21 October 2026 in Los Angeles; Smile Dental (the field
here) 35 minutes from home, Erin's getting ready 15 minutes; Allie is seven."""

from __future__ import annotations

from datetime import date

import httpx

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.travel import FakeTravel
from tests.fixtures.family import adults
from tests.fixtures.web import flash, sign_in, site
from tests.scenarios.harness import Scenario
from tests.scenarios.test_travel import HOME, at, local
from tests.scenarios.test_travel import ready as ready
from tests.scenarios.test_triage import ERIN
from tests.scenarios.test_walk_in import travel
from themi import clock
from themi.accounts import Child
from themi_home import keys
from themi_home.school import SchoolJobs

__all__ = ["site"]

MAYA = "12 Elm St, Springfield"


def allie_seven(scenario: Scenario) -> Child:
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    store = scenario.app.store
    allie = store.create_child(
        erin, "Alex", date(2019, 8, 14), nickname="Allie", pronouns="she", guardians=adults(store)
    )
    store.add_guardian(erin, allie.id, husband.id)
    scenario.app.services.get(keys.children).turn_on(erin, allie.id, "school")
    return store.get_child(allie.id)


def jobs(scenario: Scenario) -> SchoolJobs:
    return scenario.app.services.get(keys.school_jobs)


async def soccer(
    scenario: Scenario, driver: str | None, *, carpool: bool = False, gear: tuple[str, ...] = ()
) -> Child:
    allie = allie_seven(scenario)
    await jobs(scenario).activities.save(
        scenario.member("Erin"), allie.id, "soccer",
        driver_id=scenario.member(driver).id if driver else None,
        carpool_name="Maya" if carpool else "", carpool_address=MAYA if carpool else "",
        gear=list(gear),
    )  # fmt: skip
    return allie


async def test_the_drivers_leave_time_goes_through_the_carpool(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.place(MAYA, 37.74, -122.41)
    fake_travel.leg(HOME, MAYA, 10)
    fake_travel.leg(MAYA, "Smile Dental", 25)
    await soccer(scenario, "Erin", carpool=True)
    ready.add_event(ERIN, local(15), local(16), summary="Allie soccer practice",
                    location="Smile Dental")  # fmt: skip
    assert await at(scenario, 14, 0) == []  # leave 2:22 (3 at Maya's), get ready from 2:07
    assert await at(scenario, 14, 7) == [
        '"Allie soccer practice" at 3 pm, about 35 min with traffic plus picking up Maya: '
        "leave around 2:22 pm."
    ]
    (row,) = scenario.app.db.query("SELECT stop_name, stop_kind FROM travel_headsups")
    assert row == {"stop_name": "Maya, Elm St", "stop_kind": "carpool"}
    (leaving,) = travel(scenario).leavings(clock.now())
    assert leaving.stop_noun == "a pick-up"
    erin = scenario.member("Erin")
    labels = {
        x.why for x in travel(scenario).loads(erin, clock.now(), clock.now().replace(hour=23))
    }
    assert "driving there (with Allie)" in labels


async def test_a_parent_not_driving_has_their_day_unchanged(
    scenario: Scenario, ready: FakeGcal
) -> None:
    await soccer(scenario, "Husband")
    ready.add_event(ERIN, local(15), local(16), summary="Allie soccer practice",
                    location="Smile Dental")  # fmt: skip
    ready.add_event(ERIN, local(17), local(18), summary="Dentist", location="Smile Dental")
    assert await at(scenario, 14, 10) == []
    assert scenario.app.db.query("SELECT * FROM travel_headsups") == []
    assert travel(scenario).leavings(clock.now()) == []
    erin = scenario.member("Erin")
    assert travel(scenario).loads(erin, clock.now(), clock.now().replace(hour=23)) == []
    assert await at(scenario, 16, 10) == [  # her own events are as before
        '"Dentist" at 5 pm, about 35 min with traffic: leave around 4:25 pm.'
    ]


async def test_with_no_driver_set_its_as_before(scenario: Scenario, ready: FakeGcal) -> None:
    await soccer(scenario, None)
    ready.add_event(ERIN, local(15), local(16), summary="Allie soccer practice",
                    location="Smile Dental")  # fmt: skip
    assert await at(scenario, 14, 10) == [
        '"Allie soccer practice" at 3 pm, about 35 min with traffic: leave around 2:25 pm.'
    ]


async def test_the_gear_list_goes_before_it_once(scenario: Scenario, ready: FakeGcal) -> None:
    await soccer(scenario, "Erin", gear=("cleats", "shin guards", "water bottle"))
    ready.add_event(ERIN, local(15), local(16), summary="Allie soccer practice",
                    location="Smile Dental")  # fmt: skip
    await at(scenario, 12, 30)
    await scenario.run_periodic("school.gear")
    assert not [t for t in scenario.inbox("Erin") if "cleats" in t]
    for minute in (5, 20):
        await at(scenario, 13, minute)
        await scenario.run_periodic("school.gear")
    await scenario.app.outbox.flush()
    gear = [t for t in scenario.inbox("Erin") if "cleats" in t]
    assert gear == ["Soccer at 3 pm: Allie's cleats, shin guards, water bottle."]
    assert not [t for t in scenario.inbox("Husband") if "cleats" in t]


async def test_activities_on_the_page(scenario: Scenario, site: httpx.AsyncClient) -> None:
    allie = allie_seven(scenario)
    csrf = await sign_in(scenario, site, "Erin")
    page = await site.get(f"/children/activities?child={allie.id}")
    assert page.status_code == 200 and "Add one" in page.text
    husband = scenario.member("Husband")
    await site.post(
        "/children/activities",
        data={
            "csrf": csrf, "child": str(allie.id), "action": "save", "name": "piano",
            "driver": str(husband.id), "gear": "music book\n\nwater",
        },
    )  # fmt: skip
    assert "Saved: piano." in await flash(site, f"/children/activities?child={allie.id}")
    (piano,) = jobs(scenario).activities.of(allie.id)
    assert (piano.name, piano.driver_id, piano.gear) == (
        "piano",
        husband.id,
        ("music book", "water"),
    )
