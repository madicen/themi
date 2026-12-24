"""FL7: a trip's flights set its times. Erin flies HA 11 to Honolulu on Thursday 22 October
2026 at 7:25 am and HA 12 home on Saturday, landing at SFO at 8:10 pm; the flight home lands
two hours late, and coming home moves with it. On the wall: the departure card from the
evening before, and the away card with the flight home."""

from __future__ import annotations

import html
from datetime import date, datetime, time, timedelta

from tests.fakes.flights import FakeFlights
from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.travel import FakeTravel
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import web_client
from tests.integration.test_wall_screen import frame, words
from tests.scenarios.harness import Scenario
from tests.scenarios.test_flight_pickup import to
from tests.scenarios.test_flight_wall import walled as walled
from tests.scenarios.test_flights import flights, follow
from tests.scenarios.test_module_kinds import without
from tests.scenarios.test_travel import PACIFIC
from themi_home import keys
from themi_home.flight_depart import Departures
from themi_home.flight_times import AIRPORTS
from themi_home.trips import Trip, Trips

__all__ = ["walled"]
OUT = datetime(2026, 10, 22, 7, 25, tzinfo=PACIFIC)
HOME = datetime(2026, 10, 24, 20, 10, tzinfo=PACIFIC)  # lands at SFO


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=PACIFIC)


def trips(scenario: Scenario) -> Trips:
    found = scenario.app.services.maybe(keys.trips)
    assert found is not None
    return found


def trip(scenario: Scenario, trip_id: int) -> Trip:
    found = trips(scenario).get(trip_id)
    assert found is not None
    return found


async def booked(scenario: Scenario, fake_flights: FakeFlights, fake_travel: FakeTravel) -> Trip:
    for curb in (AIRPORTS["SFO"].curb, AIRPORTS["SFO"].departures_curb):
        fake_travel.place(curb, 37.6155, -122.3900)
    fake_flights.set("HA11", dep="SFO", arr="HNL", leaves=OUT,
                     lands=OUT + timedelta(hours=5, minutes=35))  # fmt: skip
    fake_flights.set("HA12", dep="HNL", arr="SFO", leaves=HOME - timedelta(hours=5, minutes=10),
                     lands=HOME)  # fmt: skip
    made = trips(scenario).make(
        scenario.member("Erin"), date(2026, 10, 22), date(2026, 10, 24),
        [scenario.member("Erin")], destination="Honolulu, HI", getting_there="fly",
    )  # fmt: skip
    for number, day in (("HA 11", "tomorrow"), ("HA 12", "Saturday")):
        scenario.primary.queue_tool_call(
            "follow_flight", follow(flight=number, day=day, who=["me"], use="ours")
        )
        scenario.primary.queue_text("On it.")
        await scenario.say("Erin", f"I'm on {number} {day}")
    return trip(scenario, made.id)


def local(moment: datetime | None) -> datetime:
    assert moment is not None
    return moment.astimezone(PACIFIC)


async def test_the_trip_follows_its_flights(
    walled: Scenario, fake_flights: FakeFlights, fake_travel: FakeTravel
) -> None:
    scenario = walled
    made = await booked(scenario, fake_flights, fake_travel)
    departures = scenario.app.services.get(Departures)
    out = next(f for f in flights(scenario).watching() if f.number == "HA11")
    leave = local(departures.leave_time(out))
    assert made.leave_at == time(leave.hour, leave.minute - leave.minute % 5)
    assert made.home_at is not None and made.home_at > time(21, 0)  # out at 9:03, then the drive
    first_home = made.home_at

    # The flight home lands two hours late: coming home moves with it
    fake_flights.move("HA12", minutes=120)
    await to(scenario, at(24, 10), "flights.watch")
    moved = trip(scenario, made.id)
    assert moved.back_on == date(2026, 10, 24)
    assert moved.home_at is not None
    day = date(2026, 10, 24)
    assert datetime.combine(day, moved.home_at) - datetime.combine(day, first_home) == timedelta(
        hours=2
    )
    # Later still, past midnight: they're back on Sunday
    fake_flights.move("HA12", minutes=300)
    await to(scenario, at(24, 11), "flights.watch")
    assert trip(scenario, made.id).back_on == date(2026, 10, 25)


def card(page: str, key: str) -> str:
    start = page.index(f'id="{key}"')
    start = page.rindex("<section", 0, start)
    return html.unescape(words(page[start : page.index("</section>", start)]))


async def test_the_departure_card_and_the_away_card(
    walled: Scenario, fake_flights: FakeFlights, fake_travel: FakeTravel
) -> None:
    scenario = walled
    await booked(scenario, fake_flights, fake_travel)
    out = next(f for f in flights(scenario).watching() if f.number == "HA11")
    async with web_client(scenario) as wall:
        await frame(scenario, wall)
        page = (await wall.get("/wall")).text
        assert f'id="flight-{out.id}"' not in page  # not before the evening
        await to(scenario, at(21, 20, 5))
        page = (await wall.get("/wall")).text
        shown = card(page, f"flight-{out.id}")
        assert shown.startswith("Erin flying · SFO On time HA 11 · San Francisco to Honolulu")
        for label in ("Up by", "Leave", "Bag drop", "At the gate 6:55 am", "Departs 7:25 am"):
            assert label in shown, shown
        assert "closes 6:40 am" in shown  # Hawaiian's 45 minutes before
        assert "Checked in" in shown and "wall-flight-ours" in page

        # Away: the flight home, when it lands, when she's home
        await to(scenario, at(23, 12))
        page = (await wall.get("/wall")).text
        away = card(page, "flight-away-1")
        assert away.startswith("Away · Honolulu, home tomorrow, Saturday 24 Oct")
        assert "Lands 8:18 pm" in away and "Home" in away


async def test_flights_without_trips(
    family: SeededFamily,
    fake_telegram: FakeTelegram,
    fake_flights: FakeFlights,
    fake_travel: FakeTravel,
) -> None:
    alone = without(family, fake_telegram, "trips", flights=fake_flights, travel=fake_travel)
    assert alone.app.services.maybe(keys.trips) is None
    assert isinstance(alone.app.services.get(Departures), Departures)
    fake_flights.set("HA11", dep="SFO", arr="HNL", leaves=OUT, lands=OUT + timedelta(hours=5))
    alone.primary.queue_tool_call(
        "follow_flight", follow(flight="HA 11", day="tomorrow", who=["me"], use="ours")
    )
    alone.primary.queue_text("On it.")
    await alone.say("Erin", "I'm on HA 11 tomorrow")
    assert flights(alone).watching()


async def test_trips_without_flights(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_travel: FakeTravel
) -> None:
    trips_alone = without(family, fake_telegram, "flights", travel=fake_travel)
    assert trips_alone.app.services.maybe(keys.flights) is None
    today = trips(trips_alone).today()  # this app's clock isn't the harness's
    made = trips(trips_alone).make(
        trips_alone.member("Erin"), today + timedelta(days=1), today + timedelta(days=3),
        [trips_alone.member("Erin")], destination="Honolulu, HI",
    )  # fmt: skip
    assert made.leave_at is None and made.home_at is None
