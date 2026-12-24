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

FL7: from the evening before, our flight (and a drop-off) is a departure card: a row of
times (up by, leave, bag drop with when it closes, at the gate, departs) and a few ticks
(checked in; with Trips, the trip's readiness list). Orange for our flight, purple for a
drop-off. With Trips, while they're away, the flight home is a card too (`extra_cards`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from themi import clock
from themi.modules import icons
from themi_home.flight_book import Flight, Flights, spaced
from themi_home.flight_depart import Departures
from themi_home.flight_follow import FlightWords
from themi_home.flight_pickup import Pickups
from themi_home.flight_times import gate_time
from themi_home.trips import day_words

AHEAD = timedelta(days=14)
MOVED = timedelta(minutes=5)  # a gate time this far from the schedule's says "was"
LATE = timedelta(minutes=10)  # this late or early is said on the chip
EVENING = time(20, 0)  # FL7: a departure's card from 8 pm the evening before
USE_WORDS = {"pickup": "Picking up", "dropoff": "Dropping off", "ours": "Flying"}


@dataclass(frozen=True)
class Tile:
    label: str
    value: str
    note: str = ""


@dataclass(frozen=True)
class Tick:
    label: str
    done: bool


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
    ticks: tuple[Tick, ...] = ()  # FL7: a departure's


@dataclass(frozen=True)
class Coming:
    use: str
    title: str  # "Dropping off Mom"
    flight: str  # "UA 2199 · San Francisco to Denver"
    day: str  # "Tomorrow", "Saturday", "Tue 5 Jan"
    time: str  # "leaves 2:35 pm", "lands about 4:30 pm", or "" with no times yet


@dataclass(frozen=True)
class FlightsShown:
    cards: tuple[FlightCard, ...]
    coming: tuple[Coming, ...]
    plane: str = icons.PLANE


def _minutes(delta: timedelta) -> int:
    return round(delta.total_seconds() / 60 / 5) * 5


class FlightWall:
    def __init__(
        self,
        flights: Flights,
        words: FlightWords,
        pickups: Pickups,
        departures: Departures | None = None,
    ) -> None:
        self.flights = flights
        self.words = words
        self.pickups = pickups
        self.departures = departures
        # FL7: more ticks on a departure card (Trips' readiness), each (flight) -> ticks
        self.ticks: list[Callable[[Flight], list[Tick]]] = []
        # FL7: more cards (Trips' away card with the flight home), each (now) -> cards
        self.extra_cards: list[Callable[[datetime], list[FlightCard]]] = []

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
            if gate is not None and now >= gate:
                return "At the gate"
            return "Taxiing" if self.flights.told(flight, "adsb-phase") == "taxiing" else "Landed"
        if reading.status == "departed":
            return "In the air"
        if flight.use != "pickup" and reading.status == "scheduled":
            arrival, planned = reading.departure, reading.scheduled_dep
        else:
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
        seen = self.flights.told(flight, "adsb-phase") is not None  # FL9: ODbL's attribution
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
            said="Position from adsb.lol (ODbL)" if seen else "",
        )

    # ----- FL7: a departure -----------------------------------------------------------

    def departure_shown(self, flight: Flight, now: datetime) -> bool:
        """From 8 pm the evening before until it's in the air."""
        reading = flight.reading
        if self.departures is None or flight.use == "pickup" or flight.status != "watching":
            return False
        if reading is None or reading.scheduled_dep is None or reading.actual_dep is not None:
            return False
        if reading.status in ("departed", "landed"):
            return False
        leaves = self.flights.local(reading.scheduled_dep)
        evening = datetime.combine(leaves.date() - timedelta(days=1), EVENING, leaves.tzinfo)
        return evening <= now < reading.departure + timedelta(minutes=30)  # type: ignore[operator]

    def departure_card(self, flight: Flight, now: datetime) -> FlightCard:
        assert self.departures is not None
        reading = flight.reading
        assert reading is not None and reading.scheduled_dep is not None
        here = self.departures.here(flight)
        title = self.doing(flight) + (f" · {here.words}" if here else "")
        route = self.words.route(reading)
        driver = self.flights.driver(flight) if flight.use == "dropoff" else None
        status = self.status(flight, now)
        at = self.words.clock
        times = self.departures.times(flight)
        leave = self.departures.leave_time(flight)
        tiles: list[Tile] = []
        up = self.departures.up_by(flight)
        if up is not None and flight.use == "ours":
            tiles.append(Tile("Up by", at(up)))
        if leave is not None and now >= leave:
            tiles.append(Tile("Leave", "On the way"))
        else:
            tiles.append(Tile("Leave", at(leave) if leave else "\u2014"))
        if times is not None and times.bag_drop_by is not None:
            closes = reading.scheduled_dep - timedelta(minutes=self.departures.cutoff(flight))
            tiles.append(Tile("Bag drop", at(times.bag_drop_by), f"closes {at(closes)}"))
        if times is not None and flight.use == "ours":
            tiles.append(Tile("At the gate", at(times.boarding), "boarding"))
        departs = reading.departure
        moved = departs is not None and abs(departs - reading.scheduled_dep) >= MOVED
        tiles.append(
            Tile(
                "Departs",
                at(departs if moved else reading.scheduled_dep),
                f"was {at(reading.scheduled_dep)}" if moved else (
                    f"gate {reading.dep_gate}" if reading.dep_gate else ""
                ),
            )
        )  # fmt: skip
        ticks: list[Tick] = []
        if flight.use == "ours":
            ticks.append(Tick("Checked in", self.flights.told(flight, "checked_in") is not None))
        for hook in self.ticks:
            ticks += hook(flight)
        return FlightCard(
            key=f"flight-{flight.id}",
            use=flight.use,
            title=title,
            flight=spaced(flight.number) + (f" · {route}" if route else ""),
            driver=f"{driver.name} driving" if driver else "",
            status=status,
            percent=None,
            tiles=tuple(tiles),
            ticks=tuple(ticks),
        )

    def doing(self, flight: Flight) -> str:
        """ "Picking up Mom", "Dropping off Dad", "Erin flying"."""
        who = self.words.who(flight)
        return f"{who} flying" if flight.use == "ours" else f"{USE_WORDS[flight.use]} {who}"

    def coming(self, flight: Flight, today: date) -> Coming:
        """F112d: a row of "Flights we're following"."""
        reading = flight.reading
        route = self.words.route(reading)
        soon = flight.day - today < timedelta(days=7)
        day = day_words(flight.day, today) if soon else f"{flight.day:%a} {flight.day.day} "
        pickup = flight.use == "pickup"
        moment = (reading.arrival if pickup else reading.departure) if reading else None
        # only another day's time, not this one's own
        about = "about " if reading is not None and reading.provisional else ""
        if reading is not None and reading.booked:
            about = ""
        return Coming(
            use=flight.use,
            title=self.doing(flight),
            flight=spaced(flight.number) + (f" · {route}" if route else ""),
            day=day[:1].upper() + day[1:] if soon else f"{day}{flight.day:%b}",
            time=f"{'lands' if pickup else 'leaves'} {about}{self.words.clock(moment)}"
            if moment
            else "",
        )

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
        leaving = [  # FL7: from the evening before
            f
            for f in self.flights.between(today, today + timedelta(days=1))
            if self.departure_shown(f, now)
        ]
        cards = [self.card(f, now) for f in todays]
        cards += [self.departure_card(f, now) for f in leaving]
        for hook in self.extra_cards:
            cards += hook(now)
        coming = [
            self.coming(f, today)
            for f in self.flights.between(today, today + AHEAD)
            if f not in todays and f not in leaving
        ]
        return FlightsShown(tuple(cards), tuple(coming))

    def cards(self) -> list[FlightsShown]:
        found = self.shown()
        return [found] if found.cards or found.coming else []
