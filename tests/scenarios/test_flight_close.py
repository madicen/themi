"""FL9: the last half-hour from adsb.lol: the plane's phases from its positions, the landing
confirmed on the ground, the gate time set when it stops, the taxi in learned; the day's
limit; and off, AirLabs every 5 minutes."""

from __future__ import annotations

from datetime import timedelta

import httpx

from tests.fakes.flights import FakeFlights, plane
from tests.fakes.gcal_api import FakeGcal
from tests.fakes.travel import FakeTravel
from tests.fixtures.web import sign_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_flight_pickup import LANDS, at, to
from tests.scenarios.test_flights import flights, follow
from tests.scenarios.test_travel import ready as ready
from themi import clock
from themi.connectors.flights.adsb import Position, position_from
from themi_home.flight_close import AIRLABS_TOO, CloseWatch, phase_of
from themi_home.flight_learn import FlightLearning
from themi_home.flight_times import AIRPORTS
from themi_home.flight_watch import CLOSE, FlightWatch
from themi_home.flights import FlightsHousehold

__all__ = ["ready"]


def test_the_phases() -> None:
    def phase(**fields: object) -> str:
        return phase_of(position_from(plane(**fields)))  # type: ignore[arg-type]

    assert phase(alt=2500) == "air"
    assert phase(alt="ground", speed=120) == "landed"
    assert phase(alt="ground", speed=15) == "taxiing"
    assert phase(alt="ground", speed=0) == "stopped"
    bare = position_from({"hex": "~A1B2C3"})  # any field may be missing
    assert bare == Position("a1b2c3", None, None, None, False, None, None)


async def coming(scenario: Scenario, fake_travel: FakeTravel, fake_flights: FakeFlights) -> None:
    """Mom's UA 1532 lands at SFO at 4:27 pm today; it's in the air by 2 pm."""
    fake_travel.place(AIRPORTS["SFO"].curb, 37.6155, -122.3900)
    fake_flights.set("UA1532", dep="ORD", arr="SFO", leaves=LANDS - timedelta(hours=4, minutes=12),
                     lands=LANDS)  # fmt: skip
    scenario.primary.queue_tool_call("follow_flight", follow(day="today"))
    scenario.primary.queue_text("On it.")
    await scenario.say("Erin", "Mom's on UA 1532 today, can you get her?")
    fake_flights.depart("UA1532", percent=60)
    await to(scenario, at(14), "flights.watch")


def turn_on(scenario: Scenario) -> None:
    scenario.app.services.store.save_household(scenario.member("Erin"), FlightsHousehold, adsb=True)


async def test_the_last_half_hour_from_adsb(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel, fake_flights: FakeFlights
) -> None:
    await coming(scenario, fake_travel, fake_flights)
    turn_on(scenario)
    fake_flights.track(
        "a1b2c3", plane(3000, 180), plane("ground", 120), plane("ground", 15),
        plane("ground", 0),
    )  # fmt: skip
    await to(scenario, at(15, 50), "flights.close")
    assert fake_flights.adsb_asked == []  # not yet: more than half an hour out
    await to(scenario, at(16, 0), "flights.close")
    assert fake_flights.adsb_asked == ["a1b2c3"]  # the plane's address, nothing else
    [flight] = flights(scenario).watching()
    watch = scenario.app.services.get(FlightWatch)
    assert watch.every(flight, clock.now()) == AIRLABS_TOO  # AirLabs as a backup only

    await to(scenario, at(16, 28), "flights.close")  # on the ground: landed
    assert scenario.inbox("Erin")[-1].startswith("She's landed.")
    await to(scenario, at(16, 30), "flights.close")  # taxiing
    await to(scenario, at(16, 32), "flights.close")  # stopped: a pause, until it agrees
    await to(scenario, at(16, 33), "flights.pickup")
    assert not scenario.inbox("Erin")[-1].startswith("At the gate")
    await to(scenario, at(16, 34), "flights.close", "flights.pickup")
    assert scenario.inbox("Erin")[-1].startswith("At the gate.")  # from the first stop, 4:32
    rows = scenario.app.db.query("SELECT what, place, minutes FROM flight_observed")
    assert [(r["what"], r["place"], r["minutes"]) for r in rows] == [("taxi", "SFO", 4)]
    learning = scenario.app.services.get(FlightLearning)
    assert learning.value("taxi", ["SFO"]) is None  # one trip isn't enough yet
    calls = len(fake_flights.adsb_asked)
    await to(scenario, at(16, 40), "flights.close")
    assert len(fake_flights.adsb_asked) == calls  # at the gate: no more lookups


async def test_off_means_airlabs_every_5(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel, fake_flights: FakeFlights
) -> None:
    await coming(scenario, fake_travel, fake_flights)
    await to(scenario, at(16, 5), "flights.close")
    [flight] = flights(scenario).watching()
    assert scenario.app.services.get(FlightWatch).every(flight, clock.now()) == CLOSE
    assert fake_flights.adsb_asked == []


async def test_the_days_limit(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel, fake_flights: FakeFlights
) -> None:
    await coming(scenario, fake_travel, fake_flights)
    turn_on(scenario)
    fake_flights.track("a1b2c3", plane(3000, 180))
    close = scenario.app.services.get(CloseWatch)
    assert close.source is not None
    for _ in range(480):  # 480 of the day's 500 used: Themi stops 20 short
        close.source.tally(200)
    await to(scenario, at(16, 5), "flights.close")
    assert fake_flights.adsb_asked == []
    [flight] = flights(scenario).watching()
    assert scenario.app.services.get(FlightWatch).every(flight, clock.now()) == CLOSE


async def test_the_page_turns_it_on_and_credits_adsb(
    scenario: Scenario,
    site: httpx.AsyncClient,
    fake_flights: FakeFlights,
    fake_travel: FakeTravel,
) -> None:
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/flights")).text
    assert "Watch the landing closely" in page
    assert "Open Database License (ODbL 1.0)" in page and "0 of 500 adsb.lol lookups" in page
