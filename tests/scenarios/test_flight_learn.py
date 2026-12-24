"""FL8: the times Flights learns: the median of the last five once there are three, a said
time winning, Got her and "we're at the gate" kept, and the Flights page saying where each
came from."""

from __future__ import annotations

from datetime import datetime, timedelta

import httpx

from tests.fakes.flights import FakeFlights
from tests.fakes.gcal_api import FakeGcal
from tests.fakes.travel import FakeTravel
from tests.fixtures.web import sign_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_flight_pickup import LANDS, at, to
from tests.scenarios.test_flights import flights, follow
from tests.scenarios.test_travel import PACIFIC
from tests.scenarios.test_travel import ready as ready
from themi import clock
from themi_home.flight_depart import Departures
from themi_home.flight_learn import FlightLearning
from themi_home.flight_pickup import Pickups
from themi_home.flight_times import AIRPORTS

__all__ = ["ready"]


def learning(scenario: Scenario) -> FlightLearning:
    return scenario.app.services.get(FlightLearning)


def test_the_median_of_the_last_five(
    scenario: Scenario, fake_flights: FakeFlights, fake_travel: FakeTravel
) -> None:
    learn = learning(scenario)
    for minutes in (40, 42):
        learn.observe("curb", "SFO:1:bag", minutes)
    assert learn.value("curb", ["SFO:1:bag"]) is None  # two trips aren't enough
    learn.observe("curb", "SFO:1:bag", 41)
    found = learn.value("curb", ["SFO:1:bag"])
    assert found is not None and (found.minutes, found.source) == (41, "learned")
    # one odd day (a lost bag) doesn't swing it
    learn.observe("curb", "SFO:1:bag", 120)
    found = learn.value("curb", ["SFO:1:bag"])
    assert found is not None and found.minutes in (41, 42)
    for minutes in (39, 43, 40):  # only the last five count
        learn.observe("curb", "SFO:1:bag", minutes)
    found = learn.value("curb", ["SFO:1:bag"])
    assert found is not None and found.minutes == 41 and found.seen == 7
    # nonsense isn't kept
    assert not learn.observe("curb", "SFO:1:bag", 0)
    assert not learn.observe("curb", "SFO:1:bag", 600)


def test_a_said_time_wins(
    scenario: Scenario, fake_flights: FakeFlights, fake_travel: FakeTravel
) -> None:
    learn = learning(scenario)
    for minutes in (35, 36, 34):
        learn.observe("security", "SFO:2:standard", minutes)
    learn.say("security", "SFO", 20, scenario.member("Erin"))
    found = learn.value("security", ["SFO:2:standard", "SFO"])
    assert found is not None and (found.minutes, found.source, found.said_by) == (
        20,
        "said",
        "Erin",
    )
    assert learn.value("security", ["OAK:-:standard", "OAK"]) is None  # another airport's own


async def test_saying_a_time_in_chat_shows_on_the_page(
    scenario: Scenario, site: httpx.AsyncClient, fake_flights: FakeFlights, fake_travel: FakeTravel
) -> None:
    scenario.primary.queue_tool_call(
        "flight_time", {"what": "security", "airport": "sfo", "minutes": 20}
    )
    scenario.primary.queue_text("Got it, 20 minutes at SFO.")
    await scenario.say("Erin", "SFO security is more like 20 minutes these days")
    found = learning(scenario).value("security", ["SFO"])
    assert found is not None and found.minutes == 20
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/flights")).text
    assert "Security · SFO" in page and "20 min" in page and "Said by Erin" in page


async def test_got_her_is_learned_and_used(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel, fake_flights: FakeFlights
) -> None:
    fake_travel.place(AIRPORTS["SFO"].curb, 37.6155, -122.3900)
    fake_flights.set("UA1532", dep="ORD", arr="SFO", leaves=LANDS - timedelta(hours=4, minutes=12),
                     lands=LANDS)  # fmt: skip
    scenario.primary.queue_tool_call("follow_flight", follow(day="today"))
    scenario.primary.queue_text("On it.")
    await scenario.say("Erin", "Mom's on UA 1532 today, can you get her?")
    [flight] = flights(scenario).watching()
    fake_flights.land("UA1532", LANDS, gate="72", belt="4")
    await to(scenario, at(16, 30), "flights.watch")
    await to(scenario, at(16, 36), "flights.pickup")  # at the gate at 4:35
    await to(scenario, at(17, 5))
    await scenario.tap("Erin", "Got her")
    learn = learning(scenario)
    place = learn.curb_places(flight)[0]
    assert place.startswith("SFO:") and place.endswith(":bag")
    rows = scenario.app.db.query("SELECT minutes FROM flight_observed WHERE place = ?", (place,))
    assert [r["minutes"] for r in rows] == [30]  # Got her at 5:05, the gate at 4:35

    # After three such pickups, the next one uses it
    for minutes in (30, 32):
        learn.observe("curb", place, minutes)
    pickups = scenario.app.services.get(Pickups)
    again = flights(scenario).get(flight.id)
    assert again is not None
    gate = pickups.gate(again)
    assert gate is not None and pickups.out(again) == gate + timedelta(minutes=30)


async def test_at_the_gate_times_security(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel, fake_flights: FakeFlights
) -> None:
    leaves = datetime(2026, 10, 21, 17, 0, tzinfo=PACIFIC)
    fake_flights.set("HA11", dep="SFO", arr="HNL", leaves=leaves,
                     lands=leaves + timedelta(hours=5, minutes=35))  # fmt: skip
    scenario.primary.queue_tool_call(
        "follow_flight", follow(flight="HA 11", day="today", who=["me"], use="ours")
    )
    scenario.primary.queue_text("On it.")
    await scenario.say("Erin", "I'm on HA 11 today")
    [flight] = flights(scenario).watching()
    times = scenario.app.services.get(Departures).times(flight)
    assert times is not None
    # at the curb at 3:50 (bag drop by 4:00); at the gate at 4:35: 25 minutes in security
    clock.advance(times.curb + timedelta(minutes=45) - clock.now())
    scenario.primary.queue_tool_call(
        "flight_time", {"what": "at_gate", "airport": "", "minutes": 0}
    )
    scenario.primary.queue_text("Have a good flight!")
    await scenario.say("Erin", "We're at the gate")
    rows = scenario.app.db.query("SELECT place, minutes FROM flight_observed")
    assert [(r["place"], r["minutes"]) for r in rows] == [("SFO:-:standard", 25)]
