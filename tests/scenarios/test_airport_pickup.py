"""F111a to F111c (bug #363, 22 Dec): picking someone up at SFO at 11:30 pm. The flight they were
on was on the family calendar with "Denver DEN" as its place, so the drive "started" in Denver (17
hours) and the wall had no card; the event's own end, 12:30 am, was refused as before its start;
and "SFO airport" was a hotel. Wednesday 21 October 2026; home is 12 Main St."""

from __future__ import annotations

from datetime import datetime

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.travel import FakeTravel
from tests.scenarios.harness import Scenario
from tests.scenarios.test_calendar_events import on_primary
from tests.scenarios.test_leaving_now import on_the_card, travel
from tests.scenarios.test_travel import HOME, PACIFIC, at, local, tool_result
from tests.scenarios.test_travel import ready as ready
from tests.scenarios.test_triage import ERIN
from themi import clock

__all__ = ["ready"]

SFO = "San Francisco International Airport, San Francisco, CA 94128"
PICKUP = "Pick up Mom at SFO airport"
FLIGHT = "Flight to San Francisco (UA 2123)"


@pytest.fixture
def airport(ready: FakeGcal, fake_travel: FakeTravel) -> FakeGcal:
    fake_travel.place(SFO, 37.6155, -122.3900)
    fake_travel.place("Denver DEN", 39.8561, -104.6737)
    fake_travel.leg(HOME, SFO, 25)
    fake_travel.leg("Denver DEN", SFO, 1072)
    return ready


async def when_to_leave(scenario: Scenario) -> str:
    await scenario.run_periodic("calendar.busy")
    scenario.primary.queue_tool_call(
        "drive_time",
        {"event": PICKUP, "from": "", "whose": "me", "arrive_by": "", "address": "",
         "stop": "", "options": False},
    )  # fmt: skip
    scenario.primary.queue_text("There you go.")
    await scenario.say("Erin", "When do I have to leave?")
    return tool_result(scenario)


# ----- F111a: a flight isn't where the drive starts --------------------------------------


async def test_the_flight_they_are_on_isnt_where_the_drive_starts(
    scenario: Scenario, airport: FakeGcal
) -> None:
    airport.add_event(ERIN, local(20, 8), local(23, 2), summary=FLIGHT, location="Denver DEN")
    airport.add_event(ERIN, local(23, 20), local(23, 55), summary=PICKUP, location=SFO)
    assert await at(scenario, 21, 6) == []  # not "17 hr 56 min: time to head out"
    result = await when_to_leave(scenario)
    assert "25 min from home" in result and "Denver" not in result
    await at(scenario, 22, 45)
    assert on_the_card(scenario) == [("Erin",)]
    assert travel(scenario).leavings(clock.now())[0].drive_minutes == 25


async def test_a_flight_from_an_airport_nearby_isnt_either(
    scenario: Scenario, airport: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.place("Oakland OAK", 37.7126, -122.2197)
    fake_travel.leg("Oakland OAK", SFO, 40)
    airport.add_event(
        ERIN, local(20), local(23), summary="Flight UA 88 to Burbank", location="Oakland OAK"
    )
    airport.add_event(ERIN, local(23, 20), local(23, 55), summary=PICKUP, location=SFO)
    assert "25 min from home" in await when_to_leave(scenario)


async def test_picking_someone_up_from_a_flight_is_still_a_stop(
    scenario: Scenario, airport: FakeGcal, fake_travel: FakeTravel
) -> None:
    """Its title says a flight, but they're at its place themselves."""
    fake_travel.leg(SFO, HOME, 25)
    fake_travel.leg(SFO, "Smile Dental", 21)
    airport.add_event(
        ERIN, local(13), local(14), summary="Pick up Mom, flight UA 1532", location=SFO
    )
    airport.add_event(ERIN, local(15), local(16), summary=PICKUP, location="Smile Dental")
    assert "21 min from Pick up Mom, flight UA 1532" in await when_to_leave(scenario)


async def test_two_events_far_from_home_still_follow_on(
    scenario: Scenario, airport: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.place("1 Pearl St, Denver, CO", 39.74, -104.98)
    fake_travel.place("9 Oak St, Denver, CO", 39.76, -104.95)
    fake_travel.leg("1 Pearl St, Denver, CO", "9 Oak St, Denver, CO", 11)
    airport.add_event(
        ERIN, local(13), local(14), summary="Meeting", location="1 Pearl St, Denver, CO"
    )
    airport.add_event(ERIN, local(15), local(16), summary=PICKUP, location="9 Oak St, Denver, CO")
    assert "11 min from Meeting" in await when_to_leave(scenario)


# ----- F111b: an evening event can end after midnight ------------------------------------


async def test_a_new_address_with_the_events_own_times_keeps_the_event(
    scenario: Scenario, airport: FakeGcal
) -> None:
    add = {"title": PICKUP, "date": "2026-10-21", "start": "23:30", "end": "",
           "location": "Smile Dental", "calendar": "mine"}  # fmt: skip
    scenario.primary.queue_tool_call("add_calendar_event", add)
    scenario.primary.queue_text("On it.")
    await scenario.say("Erin", "Put pick up Mom at SFO airport on my calendar tonight at 11:30 pm")
    made = on_primary(airport)[PICKUP]
    scenario.primary.queue_tool_call(
        "change_calendar_event",
        {"event": PICKUP, "on": "2026-10-21", "calendar": "mine", "date": "2026-10-21",
         "start": "23:30", "end": "00:30", "location": SFO, "title": PICKUP, "notes": "",
         "notes_mode": ""},
    )  # fmt: skip
    scenario.primary.queue_text("Updated.")
    await scenario.say("Erin", f'the address for SFO is "{SFO}"')
    now = on_primary(airport)[PICKUP]
    assert now["id"] == made["id"] and now["location"] == SFO
    ends = datetime.fromisoformat(now["end"]["dateTime"]).astimezone(PACIFIC)
    assert (ends.day, ends.hour, ends.minute) == (22, 0, 30)


async def test_an_added_event_ends_after_midnight(scenario: Scenario, airport: FakeGcal) -> None:
    scenario.primary.queue_tool_call(
        "add_calendar_event",
        {"title": PICKUP, "date": "2026-10-21", "start": "23:30", "end": "00:30",
         "location": SFO, "calendar": "mine"},
    )  # fmt: skip
    scenario.primary.queue_text("On it.")
    await scenario.say(
        "Erin", "Put pick up Mom at SFO airport on my calendar tonight 11:30 pm to 12:30 am"
    )
    assert "Wed 21 Oct, 11:30 pm-12:30 am" in tool_result(scenario)


# ----- F111c: "SFO airport" is the airport -----------------------------------------------


async def add_at(scenario: Scenario, title: str, location: str) -> str:
    scenario.primary.queue_tool_call(
        "add_calendar_event",
        {"title": title, "date": "2026-10-21", "start": "23:30", "end": "",
         "location": location, "calendar": "mine"},
    )  # fmt: skip
    scenario.primary.queue_text("There's a card.")
    return " ".join(await scenario.say("Erin", "I will need to do that tonight at 11:30"))


async def test_sfo_airport_is_the_airport_not_a_hotel(
    scenario: Scenario, airport: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.spot(
        "San Mateo SFO Airport Hotel", "350 N Bayshore Blvd, San Mateo, CA", 37.577, -122.34
    )
    said = await add_at(scenario, PICKUP, "SFO airport")
    assert "San Francisco International Airport" in said and "Hotel" not in said
    said = await add_at(scenario, "Drop off Grandpa", "SFO")
    assert "SFO Departures" in said


async def test_a_saved_airport_comes_first(scenario: Scenario, airport: FakeGcal) -> None:
    scenario.app.db.execute(
        "INSERT INTO places (scope, member_id, name, aliases, address, created_at, updated_at) "
        "VALUES ('family', NULL, 'SFO', '', ?, '2026-10-01', '2026-10-01')",
        (SFO,),
    )
    assert f"(at {SFO})" in await add_at(scenario, PICKUP, "SFO airport")


async def test_another_airport_is_only_ever_an_airport(
    scenario: Scenario, airport: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.spot("Napa County Airport Parking", "1 Car Park Rd, Napa, CA", 38.21, -122.28)
    said = await add_at(scenario, PICKUP, "Napa airport")
    assert "Parking" not in said and "(at Napa airport)" in said
    assert "What's its address?" in said
    fake_travel.spot("Napa County Airport", "2030 Airport Rd, Napa, CA", 38.213, -122.28)
    scenario.app.db.execute("DELETE FROM geocodes")
    assert "2030 Airport Rd" in await add_at(scenario, "Meet Grandpa", "Napa airport")
