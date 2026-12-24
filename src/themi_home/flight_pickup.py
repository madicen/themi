"""FL3: timing a pickup (the Themi Flights Plan, "Timing a pickup", "When Themi speaks" and
"Energy").

A pickup is timed forward from the gate to the traveller at the curb (`flight_times`:
off the plane, customs from another country, the bags, the walk out), and the drive back
from there. It becomes an event like any other for the travel module, on the driver's day
only: "Meeting Mom at SFO", at the airport's arrivals, starting when she's out, with no
walk-in for meeting at the curb (5 minutes early to settle) or the place's own for parking
and meeting at baggage. Travel then sends its heads-up and keeps the wall's leave card, as
for any event; Flights adds the cell phone lot, and the time to leave to its own messages.

When it lands Themi says so (`flight_landed`), and again at the gate with the belt, with
Got her. The driver's load (the drive there, the wait, the drive back) is pushed through
`services.energy` under the calendar switch, and moves with the flight.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from themi import clock
from themi.accounts import Member
from themi.channels.events import Button
from themi.channels.outbox import Priority
from themi.core.calendar_view import Entry
from themi.core.services import Services
from themi.energy.model import Load
from themi.localtime import to_utc_iso
from themi_google.travel import DRIVE_LOAD, TravelHeadsUps, WalkIn
from themi_home.flight_book import Flight, Flights, spaced
from themi_home.flight_follow import BUTTON, FlightFollow, FlightWords
from themi_home.flight_times import (
    EARLY,
    Airport,
    Step,
    airport,
    gate_time,
    out_time,
    pickup_steps,
)
from themi_home.flight_watch import FlightWatch

log = logging.getLogger(__name__)

LANDED = "flight_landed"
EVERY = timedelta(minutes=2)
LOADING = timedelta(minutes=10)  # at the curb: bags in, everyone in
SOURCE = "flight:"


class Pickups:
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
        # FL8: what's been learned for a pickup's steps, (flight) -> {step key: minutes}
        self.learned: list[Callable[[Flight], dict[str, int]]] = []
        # FL9: when the plane was seen stopped at the gate: it sets the gate time outright
        self.gate_seen: list[Callable[[Flight], datetime | None]] = []

    def install(self) -> None:
        self.travel.extra_entries.append(self.entries)
        self.travel.walk_ins_for.append(self.walk_in)
        self.travel.notes.append(self.note)
        self.travel.loaded_elsewhere.append(self.loaded)
        self.words.after_gate.append(self.out_line)
        self.words.after_move.append(self.move_line)
        self.watch.leave_times.append(self.leave_time)
        self.watch.on_reading.append(self.on_reading)
        self.services.energy.add_load_source("flights", self.loads, "calendar")
        self.follow.buttons_for["got"] = self.got_her
        self.follow.on_change.insert(0, self.find_airport)

    async def find_airport(self, flight: Flight) -> None:
        """The arrivals curb on the map now, so the first message can say when to leave."""
        here = self.here(flight)
        if flight.use == "pickup" and here is not None:
            try:
                await self.travel.place(here.curb)
            except Exception:
                log.info("The airport wasn't found on the map yet", exc_info=True)

    # ----- the times --------------------------------------------------------------------

    def here(self, flight: Flight) -> Airport | None:
        reading = flight.reading
        return airport(reading.arr_iata, reading) if reading and reading.arr_iata else None

    def steps(self, flight: Flight) -> list[Step]:
        reading, here = flight.reading, self.here(flight)
        if reading is None or here is None:
            return []
        learned: dict[str, int] = {}
        for hook in self.learned:
            learned.update(hook(flight))
        return pickup_steps(
            reading,
            here,
            bag=flight.bag,
            assistance=any(t.assistance for t in flight.travellers),
            global_entry=bool(flight.travellers) and all(t.global_entry for t in flight.travellers),
            learned=learned,
        )

    def gate(self, flight: Flight) -> datetime | None:
        if flight.reading is None:
            return None
        for hook in self.gate_seen:
            if (seen := hook(flight)) is not None:
                return seen
        learned: dict[str, int] = {}
        for hook in self.learned:
            learned.update(hook(flight))
        return gate_time(flight.reading, learned.get("taxi", 8))

    def out(self, flight: Flight) -> datetime | None:
        gate = self.gate(flight)
        learned: dict[str, int] = {}
        for hook in self.learned:
            learned.update(hook(flight))
        if gate is not None and "gate_to_curb" in learned:  # FL8: what Got her has shown
            return gate + timedelta(minutes=learned["gate_to_curb"])
        steps = self.steps(flight)
        return out_time(gate, steps) if gate is not None and steps else None

    def entry(self, flight: Flight) -> Entry | None:
        """The pickup as the driver's event, for travel alone."""
        out, here = self.out(flight), self.here(flight)
        if out is None or here is None or flight.driver_id is None:
            return None
        lead = flight.lead
        return Entry(
            member_id=flight.driver_id,
            title=f"Meeting {self.words.who(flight)} at {here.words}",
            location=here.curb,
            starts_at=out,
            ends_at=out + LOADING,
            all_day=False,
            video=False,
            source=f"{SOURCE}{flight.id}",
            calendar_id="",
            event_id=f"flight-{flight.id}",
            notes=lead.name if lead else "",
            words="",
        )

    def pickups(self) -> list[Flight]:
        return [f for f in self.flights.watching() if f.use == "pickup"]

    def flight_of(self, entry: Entry) -> Flight | None:
        source = entry.source or ""
        if not source.startswith(SOURCE):
            return None
        try:
            return self.flights.get(int(source.removeprefix(SOURCE)))
        except ValueError:
            return None

    # ----- for travel -------------------------------------------------------------------

    def entries(self, member: Member, start: datetime, end: datetime) -> list[Entry]:
        found = []
        for flight in self.pickups():
            if flight.driver_id != member.id:
                continue
            entry = self.entry(flight)
            if entry is not None and entry.ends_at > start and entry.starts_at < end:
                found.append(entry)
        return found

    def walk_in(self, member: Member, entry: Entry) -> WalkIn | None:
        flight = self.flight_of(entry)
        if flight is None or flight.use != "pickup" or flight.meet != "curb":
            return None  # parking and meeting at baggage: the place's own walk-in
        return WalkIn(0, EARLY)

    def note(self, member: Member, entry: Entry) -> str:
        flight = self.flight_of(entry)
        here = self.here(flight) if flight else None
        if flight is None or flight.use != "pickup" or here is None or not here.cell_lot:
            return ""
        return self.flights.spoken(
            flight.lead,
            f"If she isn't out when you get there, {here.cell_lot} is {here.cell_lot_minutes} "
            "minutes from arrivals.",
        )

    def recent(self) -> list[Flight]:
        """Pickups followed now, or met in the last day: whose drives are Flights' to load."""
        today = self.flights.today()
        return [
            f
            for f in self.flights.between(
                today - timedelta(days=1), today + timedelta(days=1), every=True
            )
            if f.use == "pickup" and f.status in ("watching", "done")
        ]

    def loaded(self, event_key: str) -> bool:
        return any(
            (e := self.entry(f)) is not None and self.travel.event_key(e) == event_key
            for f in self.recent()
        )

    def drive(self, flight: Flight) -> int | None:
        entry = self.entry(flight)
        driver = self.flights.driver(flight)
        if entry is None or driver is None:
            return None
        return self.travel.rough_drive(driver, entry)

    def leave_time(self, flight: Flight) -> datetime | None:
        """When the driver leaves: there `EARLY` before she's out (or parked and in, for
        meeting at baggage), the drive before that, from what's on the map already."""
        if flight.use != "pickup":
            return None
        entry, driver = self.entry(flight), self.flights.driver(flight)
        minutes = self.drive(flight)
        if entry is None or driver is None or minutes is None:
            return None
        walk = self.travel.walk_in(driver, entry, None)
        return entry.starts_at - timedelta(minutes=minutes + walk.minutes)

    def loads(self, member: Member, start: datetime, end: datetime) -> list[Load]:
        """The driver's drive to the airport and the wait (leave to out), and home."""
        found: list[Load] = []
        for flight in self.recent():
            if flight.driver_id != member.id:
                continue
            leave, out, minutes = self.leave_time(flight), self.out(flight), self.drive(flight)
            if leave is None or out is None or minutes is None:
                continue
            got = self.flights.told(flight, "got")
            if got:  # met: the drive home from then
                back = datetime.fromisoformat(got)
                found.append(Load(back, back + timedelta(minutes=minutes), DRIVE_LOAD,
                                  "driving home from the airport"))  # fmt: skip
                continue
            back = out + LOADING
            found.append(Load(leave, out, DRIVE_LOAD, "driving to the airport"))
            found.append(Load(back, back + timedelta(minutes=minutes), DRIVE_LOAD,
                              "driving home from the airport"))  # fmt: skip
        return [x for x in found if x.end > start and x.start < end]

    # ----- words ------------------------------------------------------------------------

    def out_line(self, flight: Flight) -> str:
        """ "With a checked bag she'd be out around 4:25, so leaving at 3:40 gets you there
        as she walks out." """
        out = self.out(flight) if flight.use == "pickup" else None
        if out is None:
            return ""
        steps = {s.key for s in self.steps(flight)}
        what = "With a checked bag" if flight.bag else "With carry-on only"
        if "customs" in steps:
            what += " and customs"
        line = f"{what} she'd be out around {self.words.clock(out)}"
        leave = self.leave_time(flight)
        if leave is not None:
            line += f", so leaving at {self.words.clock(leave)} gets you there as she walks out"
        return self.flights.spoken(flight.lead, line + ".")

    def move_line(self, flight: Flight, listener: Member | None) -> str:
        if flight.use != "pickup":
            return ""
        leave = self.leave_time(flight)
        if leave is None:
            out = self.out(flight)
            return (
                self.flights.spoken(flight.lead, f"She'd be out around {self.words.clock(out)}.")
                if out
                else ""
            )
        if clock.now() >= leave - timedelta(minutes=5):
            here = self.here(flight)
            wait = here.cell_lot if here and here.cell_lot else "a spot near arrivals"
            return f"If you're on the way already, {wait} is a good place to wait."
        return f"So leaving around {self.words.clock(leave)} works. Nothing to do before then."

    # ----- landing ----------------------------------------------------------------------

    async def on_reading(self, before: Flight, after: Flight) -> None:
        reading = after.reading
        if after.use != "pickup" or reading is None or reading.status != "landed":
            return
        if not self.flights.tell_once(after, "landed"):
            return
        gate = self.gate(after)
        now = clock.now()
        at = f"At gate {reading.arr_gate}" if reading.arr_gate else "At the gate"
        when = (
            f"{at} in about {max(1, round((gate - now).total_seconds() / 60))} minutes."
            if gate is not None and gate > now
            else f"{at} about now."
        )
        await self._tell(after, self.flights.spoken(after.lead, f"She's landed. {when}"),
                         "landed")  # fmt: skip

    async def tick(self) -> None:
        """At the gate: the belt, and Got her."""
        now = clock.now()
        for flight in self.pickups():
            reading = flight.reading
            gate = self.gate(flight)
            if reading is None or reading.status != "landed" or gate is None or now < gate:
                continue
            if not self.flights.tell_once(flight, "at-gate"):
                continue
            belt = (
                f" Her bags come out on belt {reading.arr_baggage}."
                if reading.arr_baggage and flight.bag
                else ""
            )
            await self._tell(
                flight,
                self.flights.spoken(flight.lead, f"At the gate.{belt}"),
                "at-gate",
                [
                    Button(
                        self.flights.spoken(flight.lead, "Got her"),
                        BUTTON,
                        {"flight": flight.id, "do": "got"},
                    )
                ],
            )

    async def _tell(
        self, flight: Flight, text: str, key: str, buttons: list[Button] | None = None
    ) -> None:
        for member in self.flights.audience(flight):
            await self.services.outbox.send(
                member,
                text,
                priority=Priority.URGENT,
                kind=LANDED,
                dedupe_key=f"flight-{key}-{flight.id}-{member.id}",
                buttons=buttons or [],
            )

    async def got_her(self, member: Member, flight: Flight) -> None:
        """Got her: the pickup is over, and when (FL8 learns the gate to the curb from it)."""
        self.flights.set_told(flight, "got", to_utc_iso(clock.now()))
        flight = self.flights.change(flight, status="done")
        await self.follow.changed(flight)
        name = self.words.who(flight)
        await self.services.outbox.send(
            member,
            f"Glad {name}'s here. I've stopped following {spaced(flight.number)}.",
            priority=Priority.REPLY,
            kind=LANDED,
        )
