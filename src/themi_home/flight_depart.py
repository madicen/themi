"""FL6: departures and drop-offs (the Themi Flights Plan, "Timing a departure and a
drop-off" and "When Themi speaks").

A departure is timed back from the scheduled departure (`flight_times.departure`): at the
gate as boarding starts, the walk to it, security (PreCheck or not), bag drop before the
airline's cutoff; then the departures curb. Our own flight goes on each flier's day as an
event at the airport, so travel adds parking (the place's own walk-in), the drive and
getting ready, and sends its heads-up as for any event. A drop-off is the same for the
driver, ending at the departures curb, with no parking.

A delay barely moves it: half a posted delay at most, and never past what makes bag drop on
the scheduled time (flights win time back; bag drop closes on the schedule).

For our flight Themi says when check-in opens (`flight_check_in`), sends the plan the evening
before with when to be up (`flight_plan`, to the driver too for a drop-off), and says a gate
change or a posted delay at once (`flight_changed`), with what it means for leaving.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, time, timedelta

from themi import clock
from themi.accounts import Member
from themi.channels.events import Button
from themi.channels.outbox import Priority
from themi.core.calendar_view import Entry
from themi.core.services import Services
from themi.energy.model import Load
from themi.localtime import to_utc_iso
from themi_google.travel import DRIVE_LOAD, TravelHeadsUps, TravelPreferences, WalkIn
from themi_home.flight_book import Flight, Flights, booking, spaced
from themi_home.flight_follow import BUTTON, FlightFollow, FlightWords
from themi_home.flight_times import (
    CHECK_IN_OPENS,
    Airport,
    Departure,
    airport,
    bag_cutoff,
    departure,
)
from themi_home.flight_watch import MOVE, SAID, FlightWatch
from themi_home.trips import day_words

log = logging.getLogger(__name__)

CHECK_IN = "flight_check_in"
PLAN = "flight_plan"
CHANGED = "flight_changed"
EVERY = timedelta(minutes=2)
PLAN_AT = time(20, 0)  # the evening before
REMIND_AT = time(19, 0)  # "Remind me tonight"
MORNING = time(11, 0)  # leaving before this: "up by"
DROP = timedelta(minutes=10)  # at the curb: bags out, goodbyes
DELAY_SAID = timedelta(minutes=10)  # a posted departure that moves this much is said
SOURCE = "flight:"


class Departures:
    def __init__(
        self,
        services: Services,
        flights: Flights,
        words: FlightWords,
        follow: FlightFollow,
        watch: FlightWatch,
        travel: TravelHeadsUps,
    ) -> None:
        self.services = services
        self.flights = flights
        self.words = words
        self.follow = follow
        self.watch = watch
        self.travel = travel
        # FL8: what's been learned for a departure's steps, (flight) -> {step key: minutes}
        self.learned: list[Callable[[Flight], dict[str, int]]] = []

    def install(self) -> None:
        self.travel.extra_entries.append(self.entries)
        self.travel.walk_ins_for.append(self.walk_in)
        self.travel.loaded_elsewhere.append(self.loaded)
        self.travel.drives.append(self.not_twice)
        self.words.after_gate.append(self.leave_line)
        self.words.after_move.append(self.move_line)
        self.watch.leave_times.append(self.leave_time)
        self.watch.on_reading.append(self.on_reading)
        self.services.energy.add_load_source("flight_dropoffs", self.loads, "calendar")
        self.follow.buttons_for["checked_in"] = self.checked_in
        self.follow.buttons_for["remind"] = self.remind
        self.follow.on_change.insert(0, self.find_airport)

    async def find_airport(self, flight: Flight) -> None:
        here = self.here(flight)
        if flight.use != "pickup" and here is not None:
            try:
                await self.travel.place(here.departures_curb)
            except Exception:
                log.info("The airport wasn't found on the map yet", exc_info=True)

    # ----- the times --------------------------------------------------------------------

    def here(self, flight: Flight) -> Airport | None:
        reading = flight.reading
        if reading is None or not reading.dep_iata:
            return None
        return airport(reading.dep_iata, reading, arriving=False)

    def times(self, flight: Flight) -> Departure | None:
        if flight.use == "pickup" or flight.reading is None:
            return None
        learned: dict[str, int] = {}
        for hook in self.learned:
            learned.update(hook(flight))
        return departure(
            flight.reading,
            airline=flight.operating[:2],
            bag=flight.bag,
            precheck=bool(flight.travellers) and all(t.precheck for t in flight.travellers),
            learned=learned,
        )

    def fliers(self, flight: Flight) -> list[Member]:
        members = {m.id: m for m in self.services.store.list_members()}
        return [members[t.member_id] for t in flight.travellers
                if t.member_id is not None and t.member_id in members]  # fmt: skip

    def goers(self, flight: Flight) -> list[Member]:
        """Who goes to the airport: each member flying, or the driver of a drop-off."""
        if flight.use == "ours":
            return self.fliers(flight)
        driver = self.flights.driver(flight) if flight.use == "dropoff" else None
        return [driver] if driver else []

    def entry(self, flight: Flight, member: Member) -> Entry | None:
        times, here = self.times(flight), self.here(flight)
        reading = flight.reading
        if times is None or here is None or reading is None or reading.scheduled_dep is None:
            return None
        if flight.use == "dropoff":
            title = f"Dropping {self.words.who(flight)} off at {here.words}"
            ends = times.curb + DROP
        else:
            title = f"{spaced(flight.number)} from {here.words}"
            ends = reading.scheduled_dep
        return Entry(
            member_id=member.id,
            title=title,
            location=here.departures_curb,
            starts_at=times.curb,
            ends_at=ends,
            all_day=False,
            video=False,
            source=f"{SOURCE}{flight.id}",
            calendar_id="",
            event_id=f"flight-{flight.id}",
            notes="",
            words="",
        )

    def departing(self) -> list[Flight]:
        return [f for f in self.flights.watching() if f.use != "pickup"]

    def flight_of(self, entry: Entry) -> Flight | None:
        source = entry.source or ""
        if not source.startswith(SOURCE):
            return None
        try:
            return self.flights.get(int(source.removeprefix(SOURCE)))
        except ValueError:
            return None

    def drive(self, flight: Flight, member: Member) -> int | None:
        entry = self.entry(flight, member)
        return self.travel.rough_drive(member, entry) if entry is not None else None

    def leave_for(self, flight: Flight, member: Member) -> datetime | None:
        entry = self.entry(flight, member)
        minutes = self.drive(flight, member)
        if entry is None or minutes is None:
            return None
        walk = self.travel.walk_in(member, entry, None)
        return entry.starts_at - timedelta(minutes=minutes + walk.minutes)

    def leave_time(self, flight: Flight) -> datetime | None:
        """The earliest of the goers' leave times (they usually go together)."""
        if flight.use == "pickup":
            return None
        found = [t for m in self.goers(flight) if (t := self.leave_for(flight, m)) is not None]
        return min(found) if found else None

    # ----- for travel -------------------------------------------------------------------

    def entries(self, member: Member, start: datetime, end: datetime) -> list[Entry]:
        found = []
        for flight in self.departing():
            if member.id not in {m.id for m in self.goers(flight)}:
                continue
            entry = self.entry(flight, member)
            if entry is not None and entry.ends_at > start and entry.starts_at < end:
                found.append(entry)
        return found

    def not_twice(self, member: Member, entry: Entry) -> bool | None:
        """F112a: a followed flight's own event on the calendar ("Flight to Denver (UA 2199)")
        is nobody's drive: Flights gives the one to the airport."""
        event = booking(entry)
        if event is None:
            return None
        day = self.flights.local(entry.starts_at).date()
        followed = self.flights.between(day, day + timedelta(days=1), every=True)
        return False if any(event.number in (f.number, f.operating) for f in followed) else None

    def walk_in(self, member: Member, entry: Entry) -> WalkIn | None:
        flight = self.flight_of(entry)
        if flight is None or flight.use != "dropoff":
            return None  # our own: the place's own parking and walk in
        return WalkIn(0, 0)

    def loaded(self, event_key: str) -> bool:
        """A drop-off's drive is Flights' load (FL3's); our own flight's is the trip's."""
        for flight in self.departing():
            if flight.use != "dropoff" or (driver := self.flights.driver(flight)) is None:
                continue
            entry = self.entry(flight, driver)
            if entry is not None and self.travel.event_key(entry) == event_key:
                return True
        return False

    def loads(self, member: Member, start: datetime, end: datetime) -> list[Load]:
        found: list[Load] = []
        for flight in self.departing():
            if flight.use != "dropoff" or flight.driver_id != member.id:
                continue
            times, leave, minutes = (
                self.times(flight),
                self.leave_for(flight, member),
                self.drive(flight, member),
            )
            if times is None or leave is None or minutes is None:
                continue
            back = times.curb + DROP
            found.append(Load(leave, times.curb, DRIVE_LOAD, "driving to the airport"))
            found.append(Load(back, back + timedelta(minutes=minutes), DRIVE_LOAD,
                              "driving home from the airport"))  # fmt: skip
        return [x for x in found if x.end > start and x.start < end]

    # ----- words ------------------------------------------------------------------------

    def leave_line(self, flight: Flight) -> str:
        """After "It leaves at 7:25 am.": what leaving when gets you."""
        times = self.times(flight)
        if times is None:
            return ""
        leave = self.leave_time(flight)
        at = self.words.clock
        if flight.use == "dropoff":
            line = f"at the departures curb by {at(times.curb)}"
            if leave is None:
                return self.flights.spoken(flight.lead, f"She'd want to be {line}.")
            return self.flights.spoken(flight.lead, f"Leaving at {at(leave)} gets her there "
                                       f"by {at(times.curb)}" + (", in time for bag drop."
                                       if flight.bag else "."))  # fmt: skip
        gets = (
            f"to bag drop by {at(times.bag_drop_by)} and the gate as boarding starts at "
            f"{at(times.boarding)}"
            if times.bag_drop_by is not None
            else f"through security and to the gate as boarding starts at {at(times.boarding)}"
        )
        if leave is None:
            return f"Be at the airport by {at(times.curb)} to get {gets}."
        return f"Leaving at {at(leave)} gets you {gets}."

    def move_line(self, flight: Flight, listener: Member | None) -> str:
        if flight.use == "pickup":
            return ""
        leave = self.leave_time(flight)
        if leave is None:
            return ""
        return f"So leaving around {self.words.clock(leave)} works."

    # ----- messages ---------------------------------------------------------------------

    async def tick(self) -> None:
        """Check-in opening, a reminder asked for, and the evening-before plan."""
        now = clock.now()
        for flight in self.departing():
            try:
                await self._check_in(flight, now)
                await self._plan(flight, now)
            except Exception:
                log.exception("A departure's message failed for flight %s", flight.id)

    def _scheduled(self, flight: Flight) -> datetime | None:
        reading = flight.reading
        return reading.scheduled_dep if reading is not None else None

    async def _check_in(self, flight: Flight, now: datetime) -> None:
        leaves = self._scheduled(flight)
        if flight.use != "ours" or leaves is None or now >= leaves or now < leaves - CHECK_IN_OPENS:
            return
        if self.flights.told(flight, "checked_in") is not None:
            return
        remind = self.flights.told(flight, "remind")
        day = day_words(flight.day, self.flights.today(now))
        if self.flights.tell_once(flight, "check-in"):
            after = (
                f"no counter {day}, only bag drop."
                if flight.bag
                else f"going straight to security {day}."
            )
            text = f"Check-in for {spaced(flight.number)} is open. Doing it now means {after}"
            await self._send(flight, text, CHECK_IN, "check-in", self._check_in_buttons(flight))
        elif (
            remind
            and now >= datetime.fromisoformat(remind)
            and self.flights.tell_once(flight, "reminded")
        ):
            await self._send(
                flight,
                f"A reminder: check in for {spaced(flight.number)} before {day}.",
                CHECK_IN,
                "check-in-reminder",
                self._check_in_buttons(flight)[:1],
            )

    def _check_in_buttons(self, flight: Flight) -> list[Button]:
        return [
            Button("Checked in", BUTTON, {"flight": flight.id, "do": "checked_in"}),
            Button("Remind me tonight", BUTTON, {"flight": flight.id, "do": "remind"}),
        ]

    async def checked_in(self, member: Member, flight: Flight) -> None:
        self.flights.set_told(flight, "checked_in", to_utc_iso(clock.now()))
        await self._reply(member, "Good, that's done.")

    async def remind(self, member: Member, flight: Flight) -> None:
        now = clock.now()
        local = self.flights.local(now)
        at = local.replace(hour=REMIND_AT.hour, minute=REMIND_AT.minute, second=0, microsecond=0)
        if at <= local + timedelta(minutes=30):
            at = local + timedelta(hours=1)
        self.flights.set_told(flight, "remind", to_utc_iso(at))
        self.flights.forget(flight, "reminded")
        await self._reply(member, f"Okay, I'll remind you at {self.words.clock(at)}.")

    async def _plan(self, flight: Flight, now: datetime) -> None:
        leaves = self._scheduled(flight)
        if leaves is None:
            return
        evening = datetime.combine(
            self.flights.local(leaves).date() - timedelta(days=1), PLAN_AT, self.flights.tz()
        )
        leave = self.leave_time(flight)
        if now < evening or leave is None or now >= leave - timedelta(hours=1):
            return
        if not self.flights.tell_once(flight, "plan"):
            return
        for member in self.goers(flight):
            text = self.plan_words(flight, member)
            if text:
                await self.services.outbox.send(
                    member, text, priority=Priority.NORMAL, kind=PLAN,
                    dedupe_key=f"flight-plan-{flight.id}-{member.id}",
                )  # fmt: skip

    def ready_minutes(self, member: Member) -> int:
        return self.services.store.preferences(member.id, TravelPreferences).getting_ready_minutes

    def up_by(self, flight: Flight) -> datetime | None:
        """FL7: when the first goer starts getting ready (the wall's "Up by")."""
        for member in self.goers(flight):
            leave = self.leave_for(flight, member)
            if leave is not None:
                return leave - timedelta(minutes=self.ready_minutes(member))
        return None

    def cutoff(self, flight: Flight) -> int:
        """Minutes before the scheduled departure that bag drop closes."""
        assert flight.reading is not None
        return bag_cutoff(flight.reading, flight.operating[:2])

    def plan_words(self, flight: Flight, member: Member) -> str:
        """ "For tomorrow: HA 11 leaves SFO at 7:25 am. Leaving at 5:35 gets you to bag drop
        by 6:15 and the gate as boarding starts at 6:55. With your usual 30 minutes to get
        ready, that's up by 5:05." """
        leave, here, leaves = (
            self.leave_for(flight, member),
            self.here(flight),
            self._scheduled(flight),
        )
        if leave is None or here is None or leaves is None:
            return ""
        day = day_words(self.flights.local(leaves).date(), self.flights.today())
        opening = f"For {day}: {self.words.number(flight)} leaves {here.words} at "
        opening += f"{self.words.clock(leaves)}."
        minutes = self.ready_minutes(member)
        start = leave - timedelta(minutes=minutes)
        if self.flights.local(leave).time() < MORNING:
            up = f"With your usual {minutes} minutes to get ready, that's up by "
            up += f"{self.words.clock(start)}."
        else:
            up = f"Getting ready starts around {self.words.clock(start)}."
        return " ".join([opening, self.leave_line(flight), up])

    async def on_reading(self, before: Flight, after: Flight) -> None:
        """`flight_changed`, our flight before it goes: a gate change, a posted delay."""
        reading, was = after.reading, before.reading
        if after.use != "ours" or reading is None or reading.actual_dep is not None:
            return
        if reading.status in ("cancelled", "diverted", "departed", "landed"):
            return
        parts: list[str] = []
        if (
            was is not None
            and was.dep_gate
            and reading.dep_gate
            and was.dep_gate != reading.dep_gate
        ):
            parts.append(f"has moved to gate {reading.dep_gate}")
        leaves = reading.departure
        said = self.flights.told(after, "departure")
        if leaves is not None:
            last = datetime.fromisoformat(said) if said else reading.scheduled_dep
            if last is not None and abs(leaves - last) >= DELAY_SAID:
                parts.append(f"now leaves at {self.words.clock(leaves)}")
                self.flights.set_told(after, "departure", to_utc_iso(leaves))
        if not parts:
            return
        text = f"{spaced(after.number)} {', and '.join(parts)}."
        leave = self.leave_time(after)
        if leave is not None:
            told = self.flights.told(after, SAID)
            moved = told is None or abs(leave - datetime.fromisoformat(told)) >= MOVE
            if moved:
                text += f" Leaving at {self.words.clock(leave)} works now."
            elif after.bag:
                text += (
                    " Bag drop still closes on the scheduled time, so leaving at "
                    f"{self.words.clock(leave)} still works."
                )
            else:
                text += f" Leaving at {self.words.clock(leave)} still works."
            self.flights.set_told(after, SAID, to_utc_iso(leave))  # said: not a flight_moved too
        key = f"changed-{reading.dep_gate}-{to_utc_iso(leaves) if leaves else ''}"
        await self._send(after, text, CHANGED, key, urgent=True)

    async def _send(
        self,
        flight: Flight,
        text: str,
        kind: str,
        key: str,
        buttons: list[Button] | None = None,
        *,
        urgent: bool = False,
    ) -> None:
        for member in self.flights.audience(flight):
            await self.services.outbox.send(
                member,
                text,
                priority=Priority.URGENT if urgent else Priority.NORMAL,
                kind=kind,
                dedupe_key=f"flight-{key}-{flight.id}-{member.id}",
                buttons=buttons or [],
            )

    async def _reply(self, member: Member, text: str) -> None:
        await self.services.outbox.send(member, text, priority=Priority.REPLY, kind=CHECK_IN)
