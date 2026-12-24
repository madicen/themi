"""FL7: Flights with Trips (the Themi Flights Plan, "Timing a departure and a drop-off": Our
flight and Trips; "The wall").

With both modules on, a trip's flights are the flights followed for its people on its days:
out, our flight on the leaving day (the earliest), and home, the last one, on the day back or
the day before (a red-eye). Nothing is stored twice: the link is worked out each time.

The flight out sets the trip's `leave_at` (the departure's leave time), and the flight home
its `home_at`: the landing, the steps from the gate to the curb, and the drive home. A
landing late enough to cross midnight moves the day back too. Both go through the `Trips`
service, so the leaving check, away mode, coming home and the travel day's load all follow
the real flights. On the wall, while they're away, the flight home is a card for whoever is
at the house: "Away · Honolulu, home Saturday 16 Jan", when it lands and when they're home.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from themi.core.calendar_view import Entry
from themi.core.services import Services
from themi_google.travel import TravelHeadsUps
from themi_home import keys
from themi_home.flight_book import Flight, Flights, spaced
from themi_home.flight_depart import Departures
from themi_home.flight_follow import FlightFollow, FlightWords
from themi_home.flight_pickup import Pickups
from themi_home.flight_wall import FlightCard, FlightWall, Tick, Tile
from themi_home.flight_watch import FlightWatch
from themi_home.trips import Trip, Trips, day_words

log = logging.getLogger(__name__)

EVERY = timedelta(minutes=30)
STEP = 5  # minutes the times are rounded to


def _down(moment: datetime) -> datetime:
    moment = moment.replace(second=0, microsecond=0)
    return moment - timedelta(minutes=moment.minute % STEP)


def _up(moment: datetime) -> datetime:
    down = _down(moment)
    return down if down == moment else down + timedelta(minutes=STEP)


class FlightTrips:
    def __init__(
        self,
        services: Services,
        flights: Flights,
        trips: Trips,
        *,
        words: FlightWords,
        follow: FlightFollow,
        watch: FlightWatch,
        pickups: Pickups,
        departures: Departures,
        travel: TravelHeadsUps,
        wall: FlightWall,
    ) -> None:
        self.services = services
        self.flights = flights
        self.trips = trips
        self.words = words
        self.follow = follow
        self.watch = watch
        self.pickups = pickups
        self.departures = departures
        self.travel = travel
        self.wall = wall

    def install(self) -> None:
        self.follow.on_change.append(self.on_change)
        self.follow.on_told.append(self.on_told)
        self.watch.on_reading.append(self.on_reading)
        self.wall.ticks.append(self.ticks)
        self.wall.extra_cards.append(self.away_cards)

    # ----- which flights ----------------------------------------------------------------

    def _ours(self, trip: Trip) -> list[Flight]:
        going = set(trip.going)
        return [
            f
            for f in self.flights.between(
                trip.leaves_on - timedelta(days=1), trip.back_on + timedelta(days=1), every=True
            )
            if f.use == "ours" and f.status != "off"
            and going & {t.member_id for t in f.travellers if t.member_id is not None}
        ]  # fmt: skip

    def out_flight(self, trip: Trip) -> Flight | None:
        return next((f for f in self._ours(trip) if f.day == trip.leaves_on), None)

    def home_flight(self, trip: Trip) -> Flight | None:
        out = self.out_flight(trip)
        found = [
            f
            for f in self._ours(trip)
            if f != out and trip.back_on - timedelta(days=1) <= f.day <= trip.back_on
        ]
        return found[-1] if found else None

    def trip_of(self, flight: Flight) -> Trip | None:
        if flight.use != "ours":
            return None
        for trip in self.trips.live():
            if flight in (self.out_flight(trip), self.home_flight(trip)):
                return trip
        return None

    # ----- the times --------------------------------------------------------------------

    def leave(self, trip: Trip) -> datetime | None:
        out = self.out_flight(trip)
        if out is None or out.status == "cancelled":
            return None
        found = self.departures.leave_time(out)
        return _down(self.flights.local(found)) if found is not None else None

    def home(self, trip: Trip) -> datetime | None:
        """The landing, the gate to the curb, and the drive home."""
        flight = self.home_flight(trip)
        if flight is None or flight.status == "cancelled":
            return None
        out, here = self.pickups.out(flight), self.pickups.here(flight)
        if out is None or here is None:
            return None
        drive = 0
        for member in self.services.store.list_members():
            if member.id in trip.going:
                drive = self.travel.rough_drive(member, self._curb(here.curb, member.id, out)) or 0
                break
        return _up(self.flights.local(out + timedelta(minutes=drive)))

    def _curb(self, location: str, member_id: int, at: datetime) -> Entry:
        return Entry(
            member_id=member_id,
            title="Coming home from the airport",
            location=location,
            starts_at=at,
            ends_at=at,
            all_day=False,
            video=False,
            source=None,
        )

    def sync(self, trip: Trip) -> Trip:
        """The trip's leave_at and home_at from its flights, when they've moved."""
        changes: dict[str, object] = {}
        leave = self.leave(trip)
        if leave is not None and leave.date() == trip.leaves_on and leave.time() != trip.leave_at:
            changes["leave_at"] = leave.time()
        home = self.home(trip)
        if home is not None:
            if home.date() > trip.back_on:  # a late landing past midnight: back a day later
                changes["back_on"] = home.date()
            if home.date() >= trip.back_on and home.time() != trip.home_at:
                changes["home_at"] = home.time()
        if not changes:
            return trip
        log.info("Trip %s follows its flights: %s", trip.id, sorted(changes))
        return self.trips.change(trip, **changes)

    def sync_all(self) -> None:
        for trip in self.trips.live():
            try:
                self.sync(trip)
            except Exception:
                log.exception("Trip %s didn't follow its flights", trip.id)

    # ----- hooks ------------------------------------------------------------------------

    async def _arrivals_on_map(self, flight: Flight) -> None:
        here = self.pickups.here(flight)
        if flight.use == "ours" and here is not None:
            try:
                await self.travel.place(here.curb)
            except Exception:
                log.info("The arrivals curb wasn't found on the map yet", exc_info=True)

    async def on_change(self, flight: Flight) -> None:
        await self._arrivals_on_map(flight)
        self.sync_all()

    def on_told(self, flight: Flight) -> None:
        if flight.use == "ours":
            self.sync_all()

    async def on_reading(self, before: Flight, after: Flight) -> None:
        if after.use != "ours":
            return
        if before.reading is None:
            await self._arrivals_on_map(after)
        self.sync_all()

    async def run(self) -> None:
        """Every half hour too: a drive that's changed, a flight found on the map."""
        self.sync_all()

    # ----- the wall ---------------------------------------------------------------------

    def ticks(self, flight: Flight) -> list[Tick]:
        trip = self.trip_of(flight)
        ready = self.services.maybe(keys.trip_ready)
        if trip is None or ready is None or flight != self.out_flight(trip):
            return []
        done, total = ready.counts(trip)
        if not total:
            return []
        return [Tick(f"Ready for the trip: {done} of {total}", done == total)]

    def away_cards(self, now: datetime) -> list[FlightCard]:
        trip = self.trips.away_trip(now)
        flight = self.home_flight(trip) if trip is not None else None
        if trip is None or flight is None:
            return []
        today = self.flights.today(now)
        where = trip.destination.split(",")[0].strip() or trip.name
        back = day_words(trip.back_on, today, dated=True)
        reading = flight.reading
        route = self.words.route(reading)
        gate = self.pickups.gate(flight)
        home = self.home(trip)
        dash = "\u2014"
        return [
            FlightCard(
                key=f"flight-away-{trip.id}",
                use="ours",
                title=f"Away · {where}, home {back}",
                flight=f"{spaced(flight.number)}" + (f" · {route}" if route else ""),
                driver="",
                status=self.wall.status(flight, now),
                percent=reading.percent
                if reading is not None and reading.status == "departed"
                else None,
                tiles=(
                    Tile("Flight home", day_words(flight.day, today), spaced(flight.number)),
                    Tile("Lands", self.words.clock(gate) if gate else dash),
                    Tile("Home", self.words.clock(home) if home else dash),
                ),
            )
        ]
