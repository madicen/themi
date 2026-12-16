"""VA5: the leaving check. On leaving day, what's done, and what Themi can see for itself.

An hour before they leave (`leave_at`; 9 am without one), each person going gets one
message, once:

    Leaving today. How the house looks:
    - The cat feeder: about 90% left.
    - The CatGenie: enough sani-solution until Wednesday.
    - The oven: off.
    - The fridge door: shut.
    Done: fill all the feeders, run the dishwasher.
    Still open: take out the trash and recycling (either of you), lock up (yours).

Devices tick the jobs they can confirm, from getting ready on: every feeder reading 80% or
more ticks "fill all the feeders", enough sani-solution ticks the cartridge, uncredited (a
device can't say who did it). The dishwasher's own module ticks "run the dishwasher" when a
cycle starts. A device that can't be read says so plainly, and its job isn't counted done.
A supply still short is said once, as a suggestion. The oven on gets [Turn it off], as the
oven's own off (`oven_off`).
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta

from themi.accounts import Member
from themi.channels.events import Button, InboundEvent
from themi.channels.outbox import Priority
from themi.core.services import Services
from themi_home import keys
from themi_home.supplies import Supply
from themi_home.trip_ready import TripReady
from themi_home.trip_supplies import TripSupplies
from themi_home.trips import Trip, Trips

log = logging.getLogger(__name__)

KIND = "trip_ready"
BUTTON = "trip_leaving"
CHECK_AT = time(9, 0)  # with no leaving time
BEFORE = timedelta(hours=1)
FULL = 80  # a feeder at or above this percent counts as filled


class TripLeaving:
    def __init__(
        self, services: Services, trips: Trips, ready: TripReady, supplies: TripSupplies
    ) -> None:
        self.services = services
        self.trips = trips
        self.ready = ready
        self.supplies = supplies

    def install(self) -> None:
        self.trips.on_tick.append(self.tick)
        self.services.button_handlers[BUTTON] = self.on_button

    def check_at(self, trip: Trip) -> datetime:
        if trip.leave_at is not None:
            return self.trips.leaves(trip) - BEFORE
        return datetime.combine(trip.leaves_on, CHECK_AT, self.trips.tz())

    async def tick(self, trip: Trip, now: datetime) -> None:
        phase = self.trips.phase(trip, now)
        if phase not in ("getting_ready", "leaving"):
            return
        await self.tick_devices(trip)
        if now >= self.check_at(trip) and self.trips.done_once(trip, "leaving-check"):
            for member in self.services.store.list_members():
                if member.id in trip.going:
                    await self.send(trip, member)

    # ----- devices tick what they can confirm --------------------------------------------

    async def tick_devices(self, trip: Trip) -> int:
        board = self.ready.board
        if board is None:
            return 0
        ticked = 0
        for item in self.ready.template():
            if not item.checked_by or item.who == "themi":
                continue
            if not all(self.confirmed(trip, check) for check in item.checked_by):
                continue
            for row in self.ready.item_rows(trip, item):
                task = board.get(int(str(row["task_id"])))
                if task.status in ("open", "snoozed") and task.assignee is not None:
                    owner = self.services.store.get_member(task.assignee)
                    await board.complete(task.id, owner, credited=False)
                    ticked += 1
        return ticked

    def confirmed(self, trip: Trip, check: str) -> bool:
        """Whether a device shows the job done now. Not readable: not done."""
        if check == "feeders":
            food = [s for s in self.supplies.all() if s.what == "food"]
            return bool(food) and all(s.left is not None and s.left >= FULL for s in food)
        if check == "sani":
            sani = [s for s in self.supplies.all() if s.what == "sani-solution"]
            today, until = self.trips.today(), self.supplies.until(trip)
            return bool(sani) and all(s.lasts(today, until) for s in sani)
        return False  # the dishwasher ticks its own; the oven and door are said, not ticked

    # ----- the message -------------------------------------------------------------------

    def lines(self, trip: Trip) -> tuple[list[str], list[Button]]:
        out: list[str] = []
        buttons: list[Button] = []
        today, until = self.trips.today(), self.supplies.until(trip)
        for supply in self.supplies.all():
            out.append(self._supply_line(supply, today, until))
        watcher = self.services.maybe(keys.smarthq)
        if watcher is not None:
            for oven in watcher.ovens():
                reading = watcher.last(oven)
                if reading is None:
                    out.append(f"{oven.title}: couldn't be read, so check it on the way out.")
                elif reading.on:
                    out.append(f"{oven.title}: on.")
                    buttons.append(Button(f"Turn the {oven.name} off", BUTTON,
                                          {"oven": oven.cavity}))  # fmt: skip
                else:
                    out.append(f"{oven.title}: off.")
        fridge = self.services.maybe(keys.fridge_device)
        if fridge is not None and fridge.device() is not None:
            door = fridge.reading().door
            out.append(
                "The fridge door: shut." if door == "shut"
                else "The fridge door: open." if door == "open"
                else "The fridge door: Themi can't see it, so check it on the way out."
            )  # fmt: skip
        return out, buttons

    def _supply_line(self, supply: Supply, today: date, until: date) -> str:
        name = supply.device[:1].upper() + supply.device[1:]
        if supply.left is None:
            return f"{name}: {supply.word or 'no level'}."
        lasts = supply.lasts(today, until)
        if supply.what == "food":
            line = f"{name}: {supply.left_words()}."
            if lasts is False:
                line += " Top it up on the way out?"
            return line
        if lasts:
            return f"{name}: enough {supply.what} until {until:%A}."
        return supply.words(today) + " Change it before you go?"

    def text(self, trip: Trip, member: Member) -> tuple[str, list[Button]]:
        when = "today" if self.trips.today() == trip.leaves_on else f"{trip.leaves_on:%A}"
        house, buttons = self.lines(trip)
        parts = [f"Leaving {when}." + (" How the house looks:" if house else "")]
        parts += [f"- {line}" for line in house]
        tasks = self.ready.tasks(trip)
        done = [t.title[:1].lower() + t.title[1:] for t in tasks if t.status == "done"]
        if done:
            parts.append("Done: " + ", ".join(done) + ".")
        still = self.ready.today_words(trip, member, trip.leaves_on)
        if still:
            parts.append("Still open: " + "; ".join(still) + ".")
        elif tasks:
            parts.append("Everything on the list is done.")
        return "\n".join(parts), buttons

    async def send(self, trip: Trip, member: Member) -> None:
        text, buttons = self.text(trip, member)
        at = self.check_at(trip)
        await self.services.outbox.send(
            member,
            text,
            priority=Priority.NORMAL,
            kind=KIND,
            buttons=buttons,
            deadline=at,
            expires=self.trips.leaves(trip) + timedelta(hours=2),
            dedupe_key=f"trip-{trip.id}-leaving",
        )

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        control = self.services.maybe(keys.oven)
        watcher = self.services.maybe(keys.smarthq)
        cavity = str(event.button.payload.get("oven") or "")
        oven = watcher.oven(cavity) if watcher is not None else None
        if control is None or oven is None:
            await self.services.outbox.send(
                event.member, "The oven isn't linked any more.", priority=Priority.REPLY,
                kind=KIND,
            )  # fmt: skip
            return
        said = await control.off(event.member, oven)
        await self.services.outbox.send(
            event.member, said.words, priority=Priority.REPLY, kind=KIND
        )
