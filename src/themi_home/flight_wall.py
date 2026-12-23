"""FL4: a followed flight on the wall (the Themi Flights Plan, "The wall").

On the day, each pickup is a card at the top of the Together column: a title ("Picking up
Mom · SFO"), the flight and route, who's driving, a status chip in plain words, a progress
bar while it's in the air, and three tiles: at the gate (with "was 3:40" after a move),
when she's out (with the belt), and when to leave (with the drive; "On the way" after).
Cancelled, the tiles go to dashes with what's known. Teal, for a pickup.

Beside it, "Flights we're following": each flight in the next two weeks, its use and its
day. The wall's own out-the-door countdown takes over at the leave time, from travel's
heads-up, as for any event. Never an energy score; a guest's card is only their name, the
flight and the times.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from themi import clock
from themi_home.flight_book import Flight, Flights, spaced
from themi_home.flight_follow import FlightWords
from themi_home.flight_pickup import Pickups
from themi_home.flight_times import gate_time
from themi_home.trips import day_words

AHEAD = timedelta(days=14)
MOVED = timedelta(minutes=5)  # a gate time this far from the schedule's says "was"
LATE = timedelta(minutes=10)  # this late or early is said on the chip
USE_WORDS = {"pickup": "Picking up", "dropoff": "Dropping off", "ours": "Flying"}


@dataclass(frozen=True)
class Tile:
    label: str
    value: str
    note: str = ""


@dataclass(frozen=True)
class FlightCard:
    key: str
    use: str  # pickup, dropoff, ours: the tint
    title: str
    flight: str  # "UA 1532 · Chicago to San Francisco"
    driver: str  # "Erin driving", or ""
    status: str  # the chip: "On time", "About 55 min late", "In the air"...
    percent: int | None  # the progress bar while in the air
    tiles: tuple[Tile, ...]
    said: str = ""  # what's known when there are no times ("the airline will rebook her")


@dataclass(frozen=True)
class Coming:
    day: str
    words: str


@dataclass(frozen=True)
class FlightsShown:
    cards: tuple[FlightCard, ...]
    coming: tuple[Coming, ...]


def _minutes(delta: timedelta) -> int:
    return round(delta.total_seconds() / 60 / 5) * 5


class FlightWall:
    def __init__(self, flights: Flights, words: FlightWords, pickups: Pickups) -> None:
        self.flights = flights
        self.words = words
        self.pickups = pickups

    def status(self, flight: Flight, now: datetime) -> str:
        reading = flight.reading
        if flight.status == "cancelled" or (reading and reading.status == "cancelled"):
            return "Cancelled"
        if reading is None:
            return "Not checked yet"
        if reading.status == "diverted":
            return "Diverted"
        if reading.status == "landed":
            gate = self.pickups.gate(flight)
            return "At the gate" if gate is not None and now >= gate else "Landed"
        if reading.status == "departed":
            return "In the air"
        arrival, planned = reading.arrival, reading.scheduled_arr
        if arrival and planned and arrival - planned >= LATE:
            return f"About {_minutes(arrival - planned)} min late"
        if arrival and planned and planned - arrival >= LATE:
            return f"About {_minutes(planned - arrival)} min early"
        return "On time"

    def card(self, flight: Flight, now: datetime) -> FlightCard:
        reading = flight.reading
        here = self.pickups.here(flight)
        title = self.doing(flight) + (f" · {here.words}" if here else "")
        route = self.words.route(reading)
        line = spaced(flight.number) + (f" · {route}" if route else "")
        driver = self.flights.driver(flight)
        status = self.status(flight, now)
        if status == "Cancelled":
            dash = "\u2014"
            lead = flight.lead
            return FlightCard(
                key=f"flight-{flight.id}",
                use=flight.use,
                title=title,
                flight=line,
                driver=f"{driver.name} driving" if driver else "",
                status=status,
                percent=None,
                tiles=(
                    Tile("At the gate", dash),
                    Tile(self._out_label(flight), dash),
                    Tile("Leave", dash),
                ),
                said=self.flights.spoken(lead, "The airline will rebook her."),
            )
        gate = self.pickups.gate(flight)
        planned = gate_time(reading.moved_by(0)) if reading else None  # the schedule's own
        was = (
            f"was {self.words.clock(planned)}"
            if gate and planned and abs(gate - planned) >= MOVED
            else ""
        )
        out = self.pickups.out(flight)
        out_note = (
            f"belt {reading.arr_baggage}"
            if reading and reading.arr_baggage and flight.bag
            else "with a bag"
            if flight.bag
            else "carry-on"
        )
        leave = self.pickups.leave_time(flight)
        drive = self.pickups.drive(flight)
        leave_tile = (
            Tile("Leave", "On the way")
            if leave is not None and now >= leave
            else Tile("Leave", self.words.clock(leave), f"{drive} min drive" if drive else "")
            if leave is not None
            else Tile("Leave", "\u2014")
        )
        in_air = reading is not None and reading.status == "departed"
        return FlightCard(
            key=f"flight-{flight.id}",
            use=flight.use,
            title=title,
            flight=line,
            driver=f"{driver.name} driving" if driver else "",
            status=status,
            percent=reading.percent if in_air and reading else None,
            tiles=(
                Tile("At the gate", self.words.clock(gate) if gate else "\u2014", was),
                Tile(self._out_label(flight), self.words.clock(out) if out else "\u2014", out_note),
                leave_tile,
            ),
        )

    def doing(self, flight: Flight) -> str:
        """ "Picking up Mom", "Dropping off Dad", "Erin flying"."""
        who = self.words.who(flight)
        return f"{who} flying" if flight.use == "ours" else f"{USE_WORDS[flight.use]} {who}"

    def _out_label(self, flight: Flight) -> str:
        return self.flights.spoken(flight.lead, "She's out")

    def shown(self, now: datetime | None = None) -> FlightsShown:
        now = now or clock.now()
        today = self.flights.today(now)
        todays = [
            f
            for f in self.flights.between(today, today, every=True)
            if f.use == "pickup" and (f.status != "done")
        ]
        coming = [
            Coming(day_words(f.day, today), f"{self.doing(f)} · {spaced(f.number)}")
            for f in self.flights.between(today, today + AHEAD)
            if f not in todays
        ]
        return FlightsShown(tuple(self.card(f, now) for f in todays), tuple(coming))

    def cards(self) -> list[FlightsShown]:
        found = self.shown()
        return [found] if found.cards or found.coming else []
