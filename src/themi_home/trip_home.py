"""VA7: coming home.

- The vacuum, while the house is empty: agreed once per trip (`trip_vacuum`, staged when
  the trip is planned), it runs once a day at 11 am while they're away and again three hours
  before they're home. A run that can't start is one held line for the welcome home; the
  vacuum's own problems while it runs are held by the trip's pause like any device's.
- The order home: the day before they're back, one Safeway cart staged (`safeway_cart`,
  the spending tier) from what came off the grocery list for the trip and what's on it now.
- Back home (the home time, or "we're back"): one `trip_home` message to each person who
  went: the held lines that still matter, and what's waiting on the landing day.
- The landing day (the day after they're back): "Unpack" and "Trip laundry" for whoever has
  the most room; one-off tasks due that day that aren't high importance, timed or
  repeating move a day.
- Leaving day and coming-home day are travel days: an energy load like EM5's drives.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import Any

from themi import clock
from themi.accounts import Member
from themi.autonomy import ExecutionContext
from themi.channels.outbox import Priority
from themi.core import keys
from themi.core.services import Services
from themi.core.wording import and_list
from themi.energy.model import Load
from themi.localtime import to_utc_iso
from themi_home.connectors.roborock import RoborockError
from themi_home.trip_away import TripAway
from themi_home.trip_food import TripFood
from themi_home.trips import Trip, Trips

log = logging.getLogger(__name__)

KIND = "trip_home"
VACUUM_CATEGORY = "trip_vacuum"
VACUUM_EXECUTOR = "trips.vacuum_ok"
VACUUM_AT = time(11, 0)
VACUUM_BEFORE_HOME = timedelta(hours=3)
TRAVEL_LOAD = 8.0  # a travel day: packing, the drive or the flight, unpacking
LANDING = ("Unpack", "Trip laundry")
EFFORT = 2


class TripHome:
    def __init__(
        self, services: Services, trips: Trips, away: TripAway, food: TripFood
    ) -> None:
        self.services = services
        self.trips = trips
        self.away = away
        self.food = food
        self.db = services.store.db

    def install(self) -> None:
        self.trips.on_change.append(self.changed)
        self.trips.on_tick.append(self.tick)
        self.trips.on_end.append(self.home)
        self.services.autonomy.executors.register(VACUUM_EXECUTOR)(self._vacuum_ok)
        self.services.energy.add_load_source("trips", self.loads, "calendar")

    # ----- the vacuum --------------------------------------------------------------------

    def robots(self) -> list[Any]:
        watcher = self.services.maybe(keys.roborock)
        return watcher.devices() if watcher is not None else []

    async def changed(self, trip: Trip, now: datetime) -> None:
        if not trip.live or not trip.empty_house or not self.robots():
            return
        if not self.trips.done_once(trip, "vacuum-asked"):
            return
        by = self._by(trip)
        await self.services.autonomy.stage(
            VACUUM_CATEGORY, by, f"Run the vacuum each day while you're away ({trip.name})",
            {"trip": trip.id}, VACUUM_EXECUTOR, expires=self.trips.home(trip),
        )  # fmt: skip

    async def _vacuum_ok(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        trip = self.trips.get(int(payload["trip"]))
        if trip is None or not trip.live:
            return "That trip's over, so nothing changed."
        self.trips.done_once(trip, "vacuum-ok")
        return "I'll run the vacuum each day while you're away, and before you're home."

    def runs_due(self, trip: Trip, now: datetime) -> list[str]:
        """The runs due now, as once-keys: today's at 11 am, the one before home."""
        if self.trips.phase(trip, now) != "away" or not trip.empty_house:
            return []
        due = []
        home = self.trips.home(trip)
        today = now.astimezone(self.trips.tz()).date()
        daily = datetime.combine(today, VACUUM_AT, self.trips.tz())
        if now >= daily and today < home.date():
            due.append(f"vacuum-{today.isoformat()}")
        if now >= home - VACUUM_BEFORE_HOME:
            due.append("vacuum-home")
        return due

    async def tick(self, trip: Trip, now: datetime) -> None:
        if self.trips.was_done(trip, "vacuum-ok"):
            due = [k for k in self.runs_due(trip, now) if self.trips.done_once(trip, k)]
            if due:
                await self.vacuum(trip, now)
        if self.trips.phase(trip, now) == "away":
            await self.order_home(trip, now)

    async def vacuum(self, trip: Trip, now: datetime) -> None:
        watcher = self.services.maybe(keys.roborock)
        if watcher is None:
            return
        for device in watcher.devices():
            try:
                await watcher.start_clean(device)
            except RoborockError as exc:
                log.info("The vacuum couldn't start for the trip: %s", exc)
                self.hold(trip, f"The vacuum couldn't start on {now:%A} ({exc}).")

    def hold(self, trip: Trip, line: str) -> None:
        for member_id in trip.going:
            self.db.execute(
                "INSERT INTO trip_held (trip_id, member_id, line) VALUES (?, ?, ?)",
                (trip.id, member_id, line),
            )

    # ----- the order home ----------------------------------------------------------------

    async def order_home(self, trip: Trip, now: datetime) -> None:
        if self.trips.today() < trip.back_on - timedelta(days=1):
            return
        await self.stage_order(trip)

    async def stage_order(self, trip: Trip) -> bool:
        safeway = self.services.maybe(keys.safeway)
        if safeway is None or safeway.open_job() is not None:
            return False
        from themi_home.safeway import CATEGORY, EXECUTOR, list_entry, name_key

        items = safeway.list_items()
        seen = {name_key(i["name"]) for i in items}
        for raw in self.food.taken_off(trip):
            name, qty = list_entry(raw)
            if name_key(name) not in seen:
                seen.add(name_key(name))
                items.append({"name": name, "qty": qty})
        if not items or not self.trips.done_once(trip, "order-home"):
            return False
        named = and_list([i["name"] for i in items])
        await self.services.autonomy.stage(
            CATEGORY, self._by(trip),
            f"{named[:1].upper()}{named[1:]} for the Safeway cart, for coming home",
            {"items": items}, EXECUTOR, expires=self.trips.home(trip),
        )  # fmt: skip
        return True

    # ----- back home ---------------------------------------------------------------------

    async def home(self, trip: Trip, now: datetime) -> None:
        landing = self.trips.today() + timedelta(days=1)
        moved = await self.landing_day(trip, landing)
        for member in self.services.store.list_members():
            if member.id in trip.going:
                await self.welcome(trip, member, landing, moved)

    async def welcome(self, trip: Trip, member: Member, landing: date, moved: int) -> None:
        parts = ["Welcome home."]
        held = list(dict.fromkeys(self.away.held_lines(trip, member)))
        if held:
            parts.append("While you were away:")
            parts += [f"- {line}" for line in held]
        else:
            parts.append("Nothing came up while you were away.")
        line = f"Tomorrow: {and_list([t.lower() for t in LANDING])}, for whoever has room."
        if moved:
            things = "thing" if moved == 1 else "things"
            line += f" {moved} other {things} moved to {landing + timedelta(days=1):%A}."
        parts.append(line)
        await self.services.outbox.send(
            member,
            "\n".join(parts),
            priority=Priority.NORMAL,
            kind=KIND,
            dedupe_key=f"trip-{trip.id}-home-{member.id}",
            expires=clock.now() + timedelta(days=1),
        )

    async def landing_day(self, trip: Trip, landing: date) -> int:
        board = self.services.maybe(keys.taskboard)
        if board is None or not self.trips.done_once(trip, "landing"):
            return 0
        moved = 0
        rows = self.db.query(
            "SELECT id FROM tasks WHERE status IN ('open', 'snoozed') AND due_on = ?",
            (landing.isoformat(),),
        )
        for row in rows:
            task = board.get(int(row["id"]))
            if (
                task.repeat is None
                and task.times_per_week is None
                and task.importance != "high"
                and task.due_time is None
            ):
                await board.reschedule(task.id, landing + timedelta(days=1))
                moved += 1
        by = self._by(trip)
        for title in LANDING:
            assignment = board.matcher.roomiest("physical", EFFORT)
            task = await board.create(by, title, "physical", EFFORT, landing, assignment=assignment)
            self.db.execute(
                "INSERT INTO trip_items (trip_id, key, member_id, task_id, note, made_at) "
                "VALUES (?, ?, NULL, ?, '', ?)",
                (trip.id, f"landing-{title.lower()}", task.id, to_utc_iso(clock.now())),
            )
        return moved

    # ----- travel days -------------------------------------------------------------------

    def loads(self, member: Member, start: datetime, end: datetime) -> list[Load]:
        found = []
        for trip in self.trips.all():
            if member.id not in trip.going or trip.status == "cancelled":
                continue
            for day, why in ((trip.leaves_on, "leaving on a trip"), (trip.back_on, "coming home")):
                day_start = datetime.combine(day, time(0), self.trips.tz())
                day_end = day_start + timedelta(days=1)
                if day_start < end and day_end > start:
                    found.append(Load(day_start, day_end, TRAVEL_LOAD, why))
        return found

    def _by(self, trip: Trip) -> Member:
        members = self.services.store.list_members()
        return next((m for m in members if m.id == trip.made_by), members[0])
