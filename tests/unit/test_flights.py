"""FL1: AirLabs' answers, the data checks, the call counter, the days and the key."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, time, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from tests.fakes.flights import KEY, FakeFlights, fixture
from tests.fixtures.family import SeededFamily
from themi import clock
from themi.connectors.flights import FlightError, Reading, Route, doubtful
from themi.connectors.flights.airlabs import reading_from, route_from
from themi.connectors.travel import Place
from themi.core.calendar_view import Entry
from themi.logs import redact
from themi.usage import UsageBook
from themi_home.flight_book import METER_KEY, MONTH_LIMIT, Flights, booking, flight_number


def book(family: SeededFamily, fake: FakeFlights | None = None) -> Flights:
    usage = UsageBook(family.db)
    services: Any = SimpleNamespace(store=family.store, usage=usage)
    return Flights(services, fake.client() if fake else None)


def thursday(fake: FakeFlights) -> None:
    fake.set(
        "UA1532",
        dep="ORD",
        arr="SFO",
        leaves=datetime(2026, 10, 22, 16, 20, tzinfo=UTC),
        lands=datetime(2026, 10, 22, 22, 32, tzinfo=UTC),
    )


# ----- AirLabs' answers -------------------------------------------------------------------


def test_an_en_route_answer_is_read_into_fields() -> None:
    r = reading_from(fixture("airlabs_en_route")["response"])
    assert (r.number, r.status, r.dep_iata, r.arr_iata) == ("UA862", "departed", "HKG", "SFO")
    assert (r.dep_country, r.arr_country) == ("HK", "US")
    assert r.scheduled_arr == datetime(2026, 12, 23, 15, 5, tzinfo=UTC)
    assert r.arrival == datetime(2026, 12, 23, 14, 54, tzinfo=UTC)  # the estimate
    assert (r.arr_terminal, r.arr_gate, r.aircraft, r.percent) == ("INTL", "G10", "B77W", 23)
    assert (r.dep_offset, r.arr_offset) == (480, -480)
    assert Reading.from_json(r.as_json()) == r


def test_the_codeshare_with_nonsense_times_is_thrown_away() -> None:
    r = reading_from(fixture("airlabs_codeshare_bad_times")["response"])
    assert r.operating == "UA1094"
    assert doubtful(r)  # landed 14 minutes after a six-hour flight left
    assert not doubtful(reading_from(fixture("airlabs_en_route")["response"]))


def test_an_arrival_before_its_departure_is_thrown_away() -> None:
    r = Reading(
        "UA1", "", "scheduled", "SFO", "LAX",
        scheduled_dep=datetime(2026, 1, 1, 10, tzinfo=UTC),
        scheduled_arr=datetime(2026, 1, 1, 9, tzinfo=UTC),
    )  # fmt: skip
    assert doubtful(r) == "it lands before it leaves"


async def test_a_codeshare_is_asked_again_by_its_operating_flight(family: SeededFamily) -> None:
    fake = FakeFlights()
    thursday(fake)
    fake.set("VA8178", dep="ORD", arr="SFO", leaves=fake.scheduled("UA1532", "dep"),
             lands=fake.scheduled("UA1532", "arr"), operating="UA1532")  # fmt: skip
    reading = await book(family, fake).ask("VA8178")
    assert reading is not None
    assert (reading.number, reading.operating) == ("VA8178", "UA1532")
    assert fake.asked == ["VA8178", "UA1532"]


async def test_an_unknown_number_is_none_and_a_bad_key_an_error(family: SeededFamily) -> None:
    fake = FakeFlights()
    assert await book(family, fake).ask("UA9999") is None
    client = fake.client()
    client.api_key = type(client.api_key)("wrong")
    with pytest.raises(FlightError):
        await client.flight("UA1532")
    fake.fail(status=500)
    with pytest.raises(FlightError):
        await fake.client().flight("UA1532")


async def test_the_counter_stops_before_the_limit(family: SeededFamily) -> None:
    fake = FakeFlights()
    thursday(fake)
    flights = book(family, fake)
    flights.calls.usage.count(METER_KEY, MONTH_LIMIT - 1)  # type: ignore[union-attr]
    assert flights.calls.allows()
    flights.calls.usage.count(METER_KEY)  # type: ignore[union-attr]
    assert not flights.calls.allows()
    with pytest.raises(FlightError, match="out of calls"):
        await flights.ask("UA1532")
    assert fake.calls == 0


# ----- days -------------------------------------------------------------------------------


def test_flight_numbers_are_read_as_people_write_them() -> None:
    assert flight_number("UA 1532") == "UA1532"
    assert flight_number("ua-0011") == "UA11"
    assert flight_number("B6 23") == "B623"
    for bad in ("1532", "UA", "12 34", "UNITED 1532"):
        with pytest.raises(ValueError):
            flight_number(bad)


def test_another_days_operation_is_moved_to_the_day_asked(family: SeededFamily) -> None:
    fake = FakeFlights()
    thursday(fake)
    flights = book(family, fake)
    reading = reading_from(fake.flights["UA1532"])
    assert flights.on_day(reading, date(2026, 10, 22), "pickup") is reading
    later = flights.on_day(reading, date(2026, 10, 24), "pickup")
    assert later is not None and later.provisional
    assert later.scheduled_arr == datetime(2026, 10, 24, 22, 32, tzinfo=UTC)
    assert flights.on_day(reading, date(2026, 11, 20), "pickup") is None


def test_the_day_is_the_arrivals_for_a_pickup(family: SeededFamily) -> None:
    """A red-eye: leaves Tuesday night in Honolulu, lands Wednesday morning here."""
    fake = FakeFlights()
    fake.set("UA1", dep="HNL", arr="SFO", leaves=datetime(2026, 10, 21, 7, 0, tzinfo=UTC),
             lands=datetime(2026, 10, 21, 12, 30, tzinfo=UTC))  # fmt: skip
    flights = book(family, fake)
    reading = reading_from(fake.flights["UA1"])
    assert flights.on_day(reading, date(2026, 10, 21), "pickup") is reading
    assert flights.on_day(reading, date(2026, 10, 20), "ours") is reading


def test_a_guests_pronouns_come_from_what_was_said(family: SeededFamily) -> None:
    flights = book(family)
    assert flights.guest("Mom").pronouns == "she"
    assert flights.guest("Sam").pronouns == "they"  # a name says nothing
    assert flights.guest("Sam", "he").pronouns == "he"
    assert flights.guest("Dad").pronouns == "he"


# ----- the key ----------------------------------------------------------------------------


async def test_the_key_is_redacted_from_logs(
    family: SeededFamily, caplog: pytest.LogCaptureFixture
) -> None:
    url = f"https://airlabs.co/api/v9/flight?flight_iata=UA1532&api_key={KEY}"
    assert KEY not in redact(url)
    fake = FakeFlights()
    thursday(fake)
    with caplog.at_level(logging.DEBUG):
        await book(family, fake).ask("UA1532")
    assert all(KEY not in redact(r.getMessage()) for r in caplog.records)


# ----- F112a: a number that's two flights a day --------------------------------------------


def legs() -> list[Route]:
    rows = fixture("airlabs_two_legs_routes")["response"]
    return [r for row in rows if (r := route_from(row)) is not None]


def test_routes_are_read_with_their_clocks_and_days() -> None:
    first, second = legs()
    assert first.leg == ("LAX", "SFO") and second.leg == ("SFO", "DEN")
    assert (second.leaves, second.minutes) == (time(14, 25), 156)
    assert (second.dep_offset, second.arr_offset) == (-480, -420)
    assert second.days == frozenset(range(7))
    assert route_from({"dep_iata": "SFO", "arr_iata": "DEN", "dep_time": "14:25"}) is None


def test_a_usual_time_keeps_each_ends_clock_and_the_day(family: SeededFamily) -> None:
    clock.freeze(datetime(2026, 12, 24, 19, 21, tzinfo=UTC))
    flights = book(family)
    usual = flights.usual("UA2199", legs()[1:], date(2027, 1, 5), "dropoff")
    assert usual is not None and usual.provisional
    assert usual.scheduled_dep == datetime(2027, 1, 5, 22, 25, tzinfo=UTC)
    assert usual.scheduled_arr == datetime(2027, 1, 6, 1, 1, tzinfo=UTC)
    # after the clocks change it's still 2:25 pm
    later = flights.usual("UA2199", legs()[1:], date(2027, 6, 1), "dropoff")
    assert later is not None and later.scheduled_dep == datetime(2027, 6, 1, 21, 25, tzinfo=UTC)
    # a red-eye that lands on the day asked left the night before
    red_eye = Route("HNL", "SFO", time(22, 0), 300, -600, -480)
    home = flights.usual("UA1", [red_eye], date(2027, 1, 5), "pickup")
    assert home is not None and home.scheduled_dep == datetime(2027, 1, 5, 8, 0, tzinfo=UTC)
    # and one that doesn't fly that weekday has no time
    mondays = Route("SFO", "DEN", time(14, 25), 156, -480, -420, frozenset({0}))
    assert flights.usual("UA2199", [mondays], date(2027, 1, 5), "dropoff") is None


async def test_the_other_leg_is_never_this_flights(family: SeededFamily) -> None:
    clock.freeze(datetime(2026, 12, 24, 19, 21, tzinfo=UTC))
    fake = FakeFlights()
    fake.answer("UA2199", "airlabs_two_legs_flight")
    flights = book(family, fake)
    flights.home = lambda: Place(37.7, -122.4)
    day = date(2026, 12, 24)  # the very day the Los Angeles leg is in the air
    found = await flights.look("UA2199", day, "dropoff", [], dep="SFO")
    assert found.reading is None and found.problem == "other"
    theirs = await flights.look("UA2199", day, "pickup", [], dep="LAX")
    assert theirs.reading is not None and theirs.reading.arr_iata == "SFO"
    # with no leg known, one that leaves far from home isn't their drop-off
    assert (await flights.look("UA2199", day, "dropoff", [])).reading is None


def test_only_a_flights_own_event_is_a_booking() -> None:
    def event(title: str, place: str = "San Francisco SFO") -> Entry:
        start = datetime(2027, 1, 5, 22, 35, tzinfo=UTC)
        return Entry(1, title, place, start, start + timedelta(hours=2, minutes=39), False, False,
                     None)  # fmt: skip

    found = booking(event("Flight to Denver (UA 2199)"))
    assert found is not None and found.booked
    assert (found.number, found.dep_iata, found.arr_city) == ("UA2199", "SFO", "Denver")
    assert booking(event("Pick up Mom, UA 2199")) is None  # their own time, not the flight's
    assert booking(event("Flight to Denver (UA 2199)", "Home")) is None
