"""FL2: the watcher's schedule, what it keeps, and the monthly limits."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

from tests.fakes.flights import FakeFlights
from tests.fixtures.family import SeededFamily
from tests.unit.test_flights import book, thursday
from themi import clock
from themi.connectors.flights import Reading
from themi_home.flight_book import METER_KEY, THRIFTY, Flight
from themi_home.flight_watch import (
    AIRBORNE,
    CLOSE,
    DAY_OF,
    FAR,
    THRIFTY_EVERY,
    FlightWatch,
    phase_every,
)

LEAVES = datetime(2026, 10, 22, 16, 20, tzinfo=UTC)
LANDS = datetime(2026, 10, 22, 22, 32, tzinfo=UTC)


def flight_with(reading: Reading | None, use: str = "pickup") -> Flight:
    return Flight(
        1, "UA1532", "UA1532", date(2026, 10, 22), use, None, True, "curb",  # type: ignore[arg-type]
        "watching", reading, None, None, None, (),
    )  # fmt: skip


def reading(
    status: str = "scheduled",
    actual_dep: datetime | None = None,
    actual_arr: datetime | None = None,
) -> Reading:
    return Reading(
        "UA1532", "", status, "ORD", "SFO",  # type: ignore[arg-type]
        scheduled_dep=LEAVES, scheduled_arr=LANDS, actual_dep=actual_dep, actual_arr=actual_arr,
    )  # fmt: skip


def test_the_schedule_by_phase() -> None:
    assert phase_every(flight_with(reading()), LEAVES - timedelta(days=2)) == FAR
    assert phase_every(flight_with(reading()), LEAVES - timedelta(hours=3)) == DAY_OF
    flying = reading("departed", actual_dep=LEAVES)
    assert phase_every(flight_with(flying), LEAVES + timedelta(hours=1)) == AIRBORNE
    assert phase_every(flight_with(flying), LANDS - timedelta(minutes=20)) == CLOSE
    landed = reading("landed", actual_dep=LEAVES, actual_arr=LANDS)
    assert phase_every(flight_with(landed), LANDS + timedelta(minutes=2)) == CLOSE
    assert phase_every(flight_with(landed), LANDS + timedelta(minutes=9)) is None  # at the gate
    assert phase_every(flight_with(flying, "ours"), LEAVES + timedelta(minutes=5)) is None
    assert phase_every(flight_with(reading("cancelled")), LEAVES) is None


def watcher(family: SeededFamily, fake: FakeFlights) -> tuple[Any, FlightWatch]:
    flights = book(family, fake)
    sent: list[tuple[str, str]] = []

    class Outbox:
        async def send(self, member: Any, text: str, **options: Any) -> None:
            sent.append((options["kind"], text))

    services: Any = SimpleNamespace(store=family.store, usage=flights.calls.usage,
                                    outbox=Outbox())  # fmt: skip
    flights.services = services
    from themi_home.flight_follow import FlightFollow, FlightWords

    words = FlightWords(flights)
    follow = FlightFollow(services, flights, words)
    watch = FlightWatch(services, flights, words, follow)
    watch.install()
    return SimpleNamespace(flights=flights, sent=sent), watch


async def followed(family: SeededFamily, fake: FakeFlights) -> tuple[Any, FlightWatch, Flight]:
    if "UA1532" not in fake.flights:
        thursday(fake)
    got, watch = watcher(family, fake)
    flights = got.flights
    mom = flights.guest("Mom")
    first = await flights.ask("UA1532")
    flight = flights.follow(family.erin, "UA1532", date(2026, 10, 22), "pickup", [mom],
                            driver=family.erin, reading=first)  # fmt: skip
    watch.remember_said(flight)
    return got, watch, flight


async def test_a_small_slip_folds_in_and_a_bigger_one_is_said(family: SeededFamily) -> None:
    fake = FakeFlights()
    clock.freeze(LEAVES - timedelta(hours=2))
    got, watch, _ = await followed(family, fake)
    fake.move("UA1532", minutes=10)
    clock.advance(DAY_OF)
    await watch.run()
    assert got.sent == []
    fake.move("UA1532", minutes=20)
    clock.advance(DAY_OF)
    await watch.run()
    assert [k for k, _ in got.sent] == ["flight_moved"]
    assert "running later" in got.sent[0][1]


async def test_cancelled_and_diverted(family: SeededFamily) -> None:
    fake = FakeFlights()
    clock.freeze(LEAVES - timedelta(hours=2))
    got, watch, flight = await followed(family, fake)
    fake.divert("UA1532")
    clock.advance(DAY_OF)
    await watch.run()
    assert got.sent[-1][0] == "flight_cancelled" and "diverted" in got.sent[-1][1]
    fake.cancel("UA1532")
    clock.advance(DAY_OF)
    await watch.run()
    assert "is cancelled" in got.sent[-1][1]
    assert got.flights.get(flight.id).status == "cancelled"
    clock.advance(DAY_OF)
    await watch.run()
    assert len(got.sent) == 2  # each said once


async def test_a_failed_call_keeps_the_last_reading(family: SeededFamily) -> None:
    fake = FakeFlights()
    clock.freeze(LEAVES - timedelta(hours=2))
    got, watch, flight = await followed(family, fake)
    kept = got.flights.get(flight.id).reading
    fake.fail()
    clock.advance(DAY_OF)
    await watch.run()
    after = got.flights.get(flight.id)
    assert after.reading == kept and after.checked_at == clock.now()


async def test_a_first_landing_waits_for_a_second_reading(family: SeededFamily) -> None:
    fake = FakeFlights()
    clock.freeze(LANDS - timedelta(minutes=20))
    thursday(fake)
    fake.depart("UA1532")
    got, watch, flight = await followed(family, fake)
    fake.land("UA1532", LANDS - timedelta(minutes=10))
    fake.flights["UA1532"]["alt"] = 3000  # "landed", still in the air
    clock.advance(CLOSE)
    await watch.run()
    assert got.flights.get(flight.id).reading.status != "landed"
    clock.advance(CLOSE)
    await watch.run()
    assert got.flights.get(flight.id).reading.status == "landed"


async def test_the_monthly_limits(family: SeededFamily) -> None:
    fake = FakeFlights()
    clock.freeze(LEAVES - timedelta(days=3))
    got, watch, flight = await followed(family, fake)
    usage = got.flights.calls.usage
    usage.count(METER_KEY, THRIFTY)
    assert watch.every(got.flights.get(flight.id), clock.now()) is None  # not today's
    clock.freeze(LEAVES - timedelta(hours=2))
    assert watch.every(got.flights.get(flight.id), clock.now()) == THRIFTY_EVERY
    usage.count(METER_KEY, 1000 - THRIFTY)
    calls = fake.calls
    clock.advance(THRIFTY_EVERY)
    await watch.run()
    await watch.run()
    assert fake.calls == calls  # none past the limit
    assert len([t for _, t in got.sent if "working from the last times" in t]) == 1


def test_a_flight_with_no_times_waits_for_the_day_before() -> None:
    """F112b: Mom's, twelve days off, was asked about every half-hour."""
    bare, day = flight_with(None), date(2026, 10, 22)
    assert phase_every(bare, LEAVES, day - timedelta(days=12)) == FAR
    assert phase_every(bare, LEAVES, day - timedelta(days=2)) == FAR
    assert phase_every(bare, LEAVES, day - timedelta(days=1)) == DAY_OF


async def test_far_off_nothing_is_asked_and_a_lost_one_ends(family: SeededFamily) -> None:
    fake = FakeFlights()
    clock.freeze(LEAVES - timedelta(days=10))
    got, watch, flight = await followed(family, fake)
    got.flights.tell_once(flight, "routes")
    calls = fake.calls
    clock.advance(FAR)
    await watch.run()
    assert fake.calls == calls
    clock.freeze(LEAVES + timedelta(days=4))  # never seen to leave
    await watch.run()
    assert got.flights.get(flight.id).status == "done"
