"""FL9: the last half-hour, from adsb.lol (the Themi Flights Plan, "Flight data" and "When
Themi checks").

Optional, on the Flights page (off by default). For a pickup in its last 30 minutes, Themi
asks adsb.lol where the plane is every 2 minutes, by the address AirLabs gave (`hex`), and
works out its phase: in the air, landed (rolling out on the runway), taxiing, stopped at the
gate. "Landed" is then confirmed with the plane on the ground, and the gate time is set
outright when it stops (twice in a row, so a pause on the taxiway isn't the gate); the taxi
in it took is learned for the airport (FL8). AirLabs is still asked, every 15 minutes, as a
backup.

Off, out of the day's lookups (adsb.lol's 500 a day, Themi stopping 20 short), or with no
address for the plane, AirLabs is asked every 5 minutes as before.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta

from themi import clock
from themi.connectors.flights import FlightError
from themi.connectors.flights.adsb import DAY_LIMIT, AdsbClient, Position
from themi.core.services import Services
from themi.localtime import to_utc_iso
from themi_home.flight_book import Flight, Flights
from themi_home.flight_learn import FlightLearning
from themi_home.flight_pickup import Pickups
from themi_home.flight_watch import FlightWatch

log = logging.getLogger(__name__)

METER_KEY = "adsb.calls"
EVERY = timedelta(minutes=2)
LAST = timedelta(minutes=30)  # how long before the arrival adsb.lol is asked
AFTER = timedelta(minutes=40)  # and how long after it, until the plane has stopped
AIRLABS_TOO = timedelta(minutes=15)  # AirLabs, as a backup, while adsb.lol watches
MARGIN = 20  # Themi stops this short of the day's limit
ROLLING = 40.0  # knots: on the ground faster than this is the landing roll
STILL = 3.0  # knots: this slow on the ground is stopped


def phase_of(position: Position) -> str:
    if not position.on_ground:
        return "air"
    speed = position.speed_kt or 0.0
    if speed > ROLLING:
        return "landed"
    if speed > STILL:
        return "taxiing"
    return "stopped"


class CloseWatch:
    def __init__(
        self,
        services: Services,
        flights: Flights,
        watch: FlightWatch,
        pickups: Pickups,
        learning: FlightLearning,
        source: AdsbClient | None,
        on: Callable[[], bool],
    ) -> None:
        self.services = services
        self.flights = flights
        self.watch = watch
        self.pickups = pickups
        self.learning = learning
        self.source = source
        self._on = on  # () -> bool: the household's setting

    def install(self) -> None:
        self.watch.closer.append(self.closer)
        self.pickups.gate_seen.append(self.gate_seen)

    # ----- whether ----------------------------------------------------------------------

    def on(self) -> bool:
        return self.source is not None and self._on()

    def used_today(self) -> int:
        usage = self.services.usage
        return usage.today(METER_KEY).count if usage is not None else 0

    def allows(self) -> bool:
        return self.used_today() < DAY_LIMIT - MARGIN

    def closing(self, flight: Flight, now: datetime) -> bool:
        """A pickup in its last half-hour, until the plane has stopped."""
        reading = flight.reading
        if flight.use != "pickup" or reading is None or not reading.hex:
            return False
        if reading.status not in ("departed", "landed") or self.gate_seen(flight) is not None:
            return False
        arrival = reading.arrival
        return arrival is not None and arrival - LAST <= now <= arrival + AFTER

    def closer(self, flight: Flight, now: datetime) -> timedelta | None:
        """For the watcher: AirLabs only as a backup while adsb.lol watches."""
        if self.on() and self.allows() and flight.reading is not None and flight.reading.hex:
            return AIRLABS_TOO
        return None

    def gate_seen(self, flight: Flight) -> datetime | None:
        seen = self.flights.told(flight, "gate-seen")
        return datetime.fromisoformat(seen) if seen else None

    # ----- the job ----------------------------------------------------------------------

    async def run(self) -> None:
        if not self.on():
            return
        now = clock.now()
        for flight in self.pickups.pickups():
            if not self.closing(flight, now):
                continue
            if not self.allows():
                log.info("adsb.lol: the day's lookups are used; AirLabs every 5 minutes")
                return
            try:
                await self._one(flight, now)
            except Exception:
                log.exception("The last half-hour of flight %s failed", flight.id)

    async def _one(self, flight: Flight, now: datetime) -> None:
        reading = flight.reading
        assert self.source is not None and reading is not None
        try:
            position = await self.source.position(reading.hex)
        except FlightError as exc:
            log.info("Flight %s: no position (%s)", flight.id, exc)
            return
        if position is None:
            return
        phase = phase_of(position)
        self.flights.set_told(flight, "adsb-phase", phase)
        if phase == "air":
            self.flights.forget(flight, "adsb-still")
            return
        self.flights.tell_once(flight, "touchdown", to_utc_iso(reading.actual_arr or now))
        if reading.status != "landed":  # on the ground: landed, whatever AirLabs says yet
            landed = replace(reading, status="landed", actual_arr=now, alt=0, read_at=now)
            after = self.flights.keep(flight, landed, now)
            await self.watch.heard(flight, after)
            flight = after
        if phase != "stopped":
            self.flights.forget(flight, "adsb-still")
            return
        if self.flights.tell_once(flight, "adsb-still", to_utc_iso(now)):
            return  # the first stop: a pause on the taxiway, until the next one agrees
        stopped = datetime.fromisoformat(self.flights.told(flight, "adsb-still") or to_utc_iso(now))
        self.flights.set_told(flight, "gate-seen", to_utc_iso(stopped))  # since the first stop
        touchdown = self.flights.told(flight, "touchdown")
        here = self.pickups.here(flight)
        if touchdown and here is not None and self.flights.tell_once(flight, "learned-taxi"):
            minutes = round((stopped - datetime.fromisoformat(touchdown)).total_seconds() / 60)
            self.learning.observe("taxi", here.code, minutes, flight)
