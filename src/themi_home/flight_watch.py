"""FL2: the watcher (the Themi Flights Plan, "When Themi checks" and "When Themi speaks").

A job every two minutes, on `themi.clock`, asks the source about each followed flight that's
due: every 30 minutes on the day before it leaves, every 10 in the air, every 5 in the last
half-hour (FL9: every 2 with adsb.lol), until it's at the gate (a pickup) or airborne (a
drop-off, our own).
Past 800 calls in a month only today's flights are asked, every 15 minutes; at 1,000 Themi
stops, says once that it's working from the last times it saw, and asks no more that month.

F112b (Michael, 24 Dec 2026): a flight further off isn't watched. It's looked up once, when it's
followed, and the source isn't asked again until the day before it; every 6 hours the calendar's
own event for it is read again, which costs nothing.

A good reading is kept, with when it was read; a failed call leaves the last one. Themi
speaks only when the time that matters moves 15 minutes or more (`flight_moved`; smaller
moves fold in, measured from the time last said), and at once for a cancellation or a
diversion (`flight_cancelled`). A move about a flight days away is told as an ordinary
message, which waits out the night.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

from themi import clock
from themi.accounts import Member
from themi.channels.events import Button
from themi.channels.outbox import Priority
from themi.connectors.flights import Reading
from themi.core.services import Services
from themi.core.tools import ToolContext, ToolFailed, tool
from themi.localtime import to_utc_iso
from themi_home import keys
from themi_home.flight_book import LEG_ASKED, RETRY, Flight, Flights, flight_number, spaced
from themi_home.flight_follow import BUTTON, WATCHING, FlightFollow, FlightWords
from themi_home.flight_times import gate_time
from themi_home.trips import day_words

log = logging.getLogger(__name__)

EVERY = timedelta(minutes=2)
FAR = timedelta(hours=6)
RETRY_AFTER = timedelta(minutes=30)  # F112b: once, after a look that failed
LOST = timedelta(days=2)  # past its day by this, with no landing or takeoff seen: over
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


def phase_every(flight: Flight, now: datetime, today: date | None = None) -> timedelta | None:
    """How often to look at the flight now, or None when there's nothing more to ask."""
    reading = flight.reading
    if reading is None and flight.day - (today or now.date()) > timedelta(days=1):
        return FAR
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
        found = phase_every(flight, now, self.flights.today(now))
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
        if self.flights.told(flight, RETRY) == "yes":
            every = min(every, RETRY_AFTER)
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
        # F112b: days away, only the calendar, unless the first look failed
        ask = not self.flights.far(flight, now) or self.flights.told(flight, RETRY) == "yes"
        if ask and not self.flights.calls.allows():
            await self._out_of_calls(flight, now)
            return
        await self.look(flight, now, ask=ask)

    async def look(self, flight: Flight, now: datetime, *, ask: bool = True) -> Flight:
        """Read the flight again, keep what's good, and say what someone must know."""
        found = await self.flights.read(flight, ask=ask)
        self.flights.asked(flight, now)
        flight = self.flights.settle(flight, found)
        if found.choices:
            if self.flights.told(flight, LEG_ASKED) is None:
                await self.follow.ask_leg(flight, found.choices)
            return flight
        reading = found.reading
        if reading is None:
            if found.problem:
                log.info("Flight %s: no new reading (%s)", flight.id, found.problem)
            return flight
        if not self._believe_landing(flight, reading):
            return flight
        after = self.flights.keep(flight, reading, now)
        await self.heard(flight, after)
        return self.flights.get(flight.id) or after

    async def check_now(self, flight: Flight, member: Member) -> str:
        """F112c: asked in chat: a look now, within the month's calls, and what's known."""
        now = clock.now()
        if self.flights.calls.allows():
            flight = await self.look(flight, now)
        reading, words = flight.reading, self.words
        route = f", {found}" if (found := words.route(reading)) else ""
        lines = [
            f"{words.whose(flight, member)}, {words.number(flight)}{route}, "
            f"{day_words(flight.day, self.flights.today(now), dated=True)}.",
            words.first_time(flight),
        ]
        if reading is not None:
            if reading.status not in ("scheduled", "unknown"):
                lines.append(f"Status: {reading.status}.")
            best = reading.arrival if flight.use == "pickup" else reading.departure
            planned = reading.scheduled_arr if flight.use == "pickup" else reading.scheduled_dep
            if best is not None and best != planned:
                verb = "lands" if flight.use == "pickup" else "leaves"
                lines.append(f"It now {verb} at {words.clock(best)}.")
            lines += [line for hook in words.after_gate if (line := hook(flight))]
        if not self.flights.calls.allows():
            lines.append(
                "This month's flight lookups are used up, so this is from the last look"
                + (f" ({words.clock(flight.read_at)})." if flight.read_at else ".")
            )
        if self.flights.far(flight, now):
            start = day_words(flight.day - timedelta(days=1), self.flights.today(now), dated=True)
            lines.append(f"Themi starts checking it regularly {start}, the day before.")
        elif flight.watching:
            lines.append("Themi is checking it regularly now.")
        return " ".join(lines) + "\n(Say only this: no other reason or date for the airline.)"

    def _over(self, flight: Flight, now: datetime) -> bool:
        reading = flight.reading
        if now.date() > flight.day + LOST:  # F112b: nor watched for ever on a usual time
            return True
        if reading is None:
            return False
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
        if before.reading is None:  # F112a: followed without times, and now it has them
            await self._times_found(after)
            return
        await self._maybe_moved(after)

    async def _times_found(self, flight: Flight) -> None:
        for member in self.flights.audience(flight):
            await self.services.outbox.send(
                member, self.words.times_found(flight), priority=Priority.NORMAL, kind=WATCHING,
                dedupe_key=f"flight-times-{flight.id}-{member.id}",
                buttons=self.words.buttons(flight),
            )  # fmt: skip
        self.remember_said(flight)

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


# ----- F112c: "has the schedule not been published?" ------------------------------------------


def _which(flights: Flights, said: str) -> list[Flight]:
    """The followed flights they mean: by number, by who's on it ("Mom's flight"), or all."""
    watching = flights.watching()
    try:
        number = flight_number(said)
    except ValueError:
        words = set(re.findall(r"[a-z]+", said.lower().replace("'s", "").replace("\u2019s", "")))
        named = [f for f in watching if words & {t.name.lower() for t in f.travellers}]
        return named or watching
    return [f for f in watching if number in (f.number, f.operating)]


@tool(
    "check_flight",
    "Check a followed flight's times now, and say what's known: 'has Mom's flight got a time "
    "yet?', 'is UA 1532 on time?', 'has the schedule not been published?'. Call it whenever they "
    "ask about a flight Themi follows, and never say you'll check without calling it. flight: "
    "the number as said, or who's on it ('Mom'), '' for the one they're talking about. A flight "
    "not followed yet is follow_flight.",
    {"flight": {"type": "string", "description": "The number, or who's on it, or ''."}},
)
async def check_flight(ctx: ToolContext, args: dict[str, Any]) -> str:
    flights, watch = ctx.services.maybe(keys.flights), ctx.services.maybe(FlightWatch)
    if flights is None or watch is None:
        raise ToolFailed("Flights isn't set up.")
    said = " ".join(str(args.get("flight") or "").split())
    found = _which(flights, said)
    if not found:
        raise ToolFailed(f"Themi isn't following {said or 'any flight'}. follow_flight adds one.")
    if len(found) > 1:
        listed = "; ".join(
            f"{watch.words.whose(f, ctx.member)}, {spaced(f.number)}, {f.day:%a %-d %b}"
            for f in found
        )
        return f"More than one flight is followed: {listed}. Ask which."
    return await watch.check_now(found[0], ctx.member)
