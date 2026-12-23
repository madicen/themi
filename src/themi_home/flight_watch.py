"""FL2: the watcher (the Themi Flights Plan, "When Themi checks" and "When Themi speaks").

A job every two minutes, on `themi.clock`, asks the source about each followed flight that's
due, on the plan's schedule: every 6 hours while it's more than a day off, every 30 minutes
on the day before it leaves, every 10 in the air, every 5 in the last half-hour (FL9: every
2 with adsb.lol), until it's at the gate (a pickup) or airborne (a drop-off, our own).
Past 800 calls in a month only today's flights are asked, every 15 minutes; at 1,000 Themi
stops, says once that it's working from the last times it saw, and asks no more that month.

A good reading is kept, with when it was read; a failed call leaves the last one. Themi
speaks only when the time that matters moves 15 minutes or more (`flight_moved`; smaller
moves fold in, measured from the time last said), and at once for a cancellation or a
diversion (`flight_cancelled`). A move about a flight days away is told as an ordinary
message, which waits out the night.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from themi import clock
from themi.channels.events import Button
from themi.channels.outbox import Priority
from themi.connectors.flights import Reading
from themi.core.services import Services
from themi.localtime import to_utc_iso
from themi_home.flight_book import Flight, Flights, spaced
from themi_home.flight_follow import BUTTON, WATCHING, FlightFollow, FlightWords
from themi_home.flight_times import gate_time

log = logging.getLogger(__name__)

EVERY = timedelta(minutes=2)
FAR = timedelta(hours=6)
DAY_OF = timedelta(minutes=30)
AIRBORNE = timedelta(minutes=10)
LAST_HALF_HOUR = timedelta(minutes=30)
CLOSE = timedelta(minutes=5)
THRIFTY_EVERY = timedelta(minutes=15)
MOVE = timedelta(minutes=15)  # a move this big is said; smaller ones fold in
DONE_AFTER = timedelta(hours=3)  # past the gate (or takeoff) by this, it's over
GROUND = 50  # metres: a plane this low with "landed" is on the ground
MOVED = "flight_moved"
CANCELLED = "flight_cancelled"
SAID = "said"  # flight_told: the time last said, from which a move is measured


def phase_every(flight: Flight, now: datetime) -> timedelta | None:
    """How often to ask about the flight now, or None when there's nothing more to ask."""
    reading = flight.reading
    if reading is None or reading.provisional:
        if reading is not None and reading.departure is not None:
            return FAR if reading.departure - now > timedelta(days=1) else DAY_OF
        return DAY_OF
    if reading.status == "cancelled":
        return None
    departure, arrival = reading.departure, reading.arrival
    airborne = reading.status in ("departed", "landed", "diverted") or (
        reading.actual_dep is not None
    )
    if airborne and flight.use != "pickup":
        return None  # a drop-off or our own: nothing more once it's in the air
    if reading.status == "landed":
        gate = gate_time(reading)
        return None if gate is None or now >= gate else CLOSE
    if airborne:
        if arrival is not None and arrival - now <= LAST_HALF_HOUR:
            return CLOSE
        return AIRBORNE
    if departure is not None and departure - now > timedelta(days=1):
        return FAR
    return DAY_OF


class FlightWatch:
    def __init__(
        self, services: Services, flights: Flights, words: FlightWords, follow: FlightFollow
    ) -> None:
        self.services = services
        self.flights = flights
        self.words = words
        self.follow = follow
        # FL3, FL6: the time that matters for a flight (the leave time), first said wins;
        # without one, the gate time for a pickup and the departure otherwise.
        self.leave_times: list[Callable[[Flight], datetime | None]] = []
        # FL3 on: what to do with each new good reading, (flight before, flight after)
        self.on_reading: list[Callable[[Flight, Flight], object]] = []
        # FL9: a closer look in the last half-hour, (flight) -> how often, or None
        self.closer: list[Callable[[Flight, datetime], timedelta | None]] = []

    def install(self) -> None:
        self.follow.on_told.append(self.remember_said)
        self.follow.on_change.append(self.remember_said)  # a button's new times were said

    # ----- the time that matters ------------------------------------------------------------

    def key_time(self, flight: Flight) -> datetime | None:
        for hook in self.leave_times:
            if (found := hook(flight)) is not None:
                return found
        reading = flight.reading
        if reading is None:
            return None
        return gate_time(reading) if flight.use == "pickup" else reading.departure

    def remember_said(self, flight: Flight) -> None:
        """The time just told, so the next move is measured from it."""
        found = self.key_time(flight)
        if found is not None:
            self.flights.set_told(flight, SAID, to_utc_iso(found))

    # ----- the job --------------------------------------------------------------------------

    def every(self, flight: Flight, now: datetime) -> timedelta | None:
        found = phase_every(flight, now)
        if found is None:
            return None
        if found == CLOSE:
            for hook in self.closer:
                if (closer := hook(flight, now)) is not None:
                    return closer
        if self.flights.calls.thrifty():
            return THRIFTY_EVERY if self._today(flight, now) else None
        return found

    def _today(self, flight: Flight, now: datetime) -> bool:
        return flight.day <= self.flights.today(now)

    def due(self, flight: Flight, now: datetime) -> bool:
        every = self.every(flight, now)
        if every is None:
            return False
        return flight.checked_at is None or now - flight.checked_at >= every - timedelta(seconds=5)

    async def run(self) -> None:
        now = clock.now()
        for flight in self.flights.watching():
            try:
                await self._one(flight, now)
            except Exception:
                log.exception("Watching flight %s failed", flight.id)

    async def _one(self, flight: Flight, now: datetime) -> None:
        if self._over(flight, now):
            self.flights.change(flight, status="done")
            return
        if not self.due(flight, now):
            return
        if not self.flights.calls.allows():
            await self._out_of_calls(flight, now)
            return
        reading, problem = await self.flights.read(flight)
        self.flights.asked(flight, now)
        if reading is None:
            if problem:
                log.info("Flight %s: no new reading (%s)", flight.id, problem)
            return
        if not self._believe_landing(flight, reading):
            return
        before = flight
        after = self.flights.keep(flight, reading, now)
        await self.heard(before, after)

    def _over(self, flight: Flight, now: datetime) -> bool:
        reading = flight.reading
        if reading is None:
            return now.date() > flight.day + timedelta(days=2)
        end = gate_time(reading) if flight.use == "pickup" else reading.departure
        return end is not None and now > end + DONE_AFTER and reading.status != "scheduled"

    def _believe_landing(self, flight: Flight, reading: Reading) -> bool:
        """The plan's check: "landed" counts with the plane on the ground, or a second
        reading that agrees."""
        if reading.status != "landed":
            self.flights.forget(flight, "landed-once")
            return True
        if flight.reading is not None and flight.reading.status == "landed":
            return True
        if reading.alt is not None and reading.alt <= GROUND:
            return True
        return not self.flights.tell_once(flight, "landed-once")  # the first: wait for a second

    # ----- what it hears ----------------------------------------------------------------------

    async def heard(self, before: Flight, after: Flight) -> None:
        """A new good reading: say what someone must know."""
        reading = after.reading
        assert reading is not None
        for hook in self.on_reading:
            try:
                result = hook(before, after)
                if hasattr(result, "__await__"):
                    await result  # type: ignore[misc]
            except Exception:
                log.exception("A flight's reading hook failed for flight %s", after.id)
        if reading.status in ("cancelled", "diverted"):
            await self._cancelled(after, reading)
            return
        await self._maybe_moved(after)

    async def _maybe_moved(self, flight: Flight) -> None:
        now_time = self.key_time(flight)
        said = self.flights.told(flight, SAID)
        if now_time is None:
            return
        if not said:
            self.flights.set_told(flight, SAID, to_utc_iso(now_time))
            return
        was = datetime.fromisoformat(said)
        if abs(now_time - was) < MOVE:
            return  # folds in
        self.flights.set_told(flight, SAID, to_utc_iso(now_time))
        later = now_time > was
        soon = flight.day <= self.flights.today() + timedelta(days=1)
        for member in self.flights.audience(flight):
            await self.services.outbox.send(
                member,
                self.words.moved(flight, later=later, listener=member),
                priority=Priority.NORMAL,
                kind=MOVED if soon else WATCHING,  # days away: it waits out the night
                dedupe_key=f"flight-moved-{flight.id}-{member.id}-{to_utc_iso(now_time)}",
            )

    async def _cancelled(self, flight: Flight, reading: Reading) -> None:
        key = reading.status
        if not self.flights.tell_once(flight, key):
            return
        if reading.status == "cancelled":
            flight = self.flights.change(flight, status="cancelled")
            await self.follow.changed(flight)
        for member in self.flights.audience(flight):
            buttons = (
                [Button("Tell me the new flight", BUTTON, {"flight": flight.id, "do": "new"})]
                if reading.status == "cancelled"
                else []
            )
            await self.services.outbox.send(
                member,
                self.words.cancelled(flight, reading, listener=member),
                priority=Priority.URGENT,
                kind=CANCELLED,
                dedupe_key=f"flight-{key}-{flight.id}-{member.id}",
                buttons=buttons,
            )

    async def _out_of_calls(self, flight: Flight, now: datetime) -> None:
        month = now.strftime("%Y-%m")
        if not self.flights.tell_once(flight, f"out-of-calls-{month}"):
            return
        for member in self.flights.audience(flight):
            await self.services.outbox.send(
                member,
                f"I've used this month's flight lookups, so for {spaced(flight.number)} I'm "
                "working from the last times I saw"
                + (f" ({self.words.clock(flight.read_at)})." if flight.read_at else "."),
                priority=Priority.NORMAL,
                kind=WATCHING,
                dedupe_key=f"flight-out-of-calls-{month}-{member.id}",
            )
