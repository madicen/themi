"""VA9: the wall while everyone's away, and the pet-sitter's checklist.

- While the house is empty the wall shows an away screen over everything: "Back Sunday",
  how home is (the feeders, the litter box), and nothing that asks anything of anyone. The
  wall's alerts are off until the day they come home.
- With a sitter coming, during the sitter's day (8:00 to 20:00 to start) the away screen
  shows the checklist: one column per animal at home this trip, big tap targets. The sitter
  can only tick (and untick); ticks are each day's. Items about the feeders or the litter box
  tick themselves from the devices. What's still open at the end of the day is one held
  line for the welcome home; the morning message says how yesterday went.
- An animal staying elsewhere this trip (trip_update's animals_away) has no column, and
  gets a drop-off task for leaving day and a pick-up task for the day back.

The list itself is the household's `sitter_list`, edited on the Trips module's page.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from themi import clock
from themi.accounts import Member
from themi.core.services import Services
from themi.localtime import to_utc_iso
from themi_home import keys
from themi_home.trip_ready import TripReady
from themi_home.trip_supplies import TripSupplies
from themi_home.trips import Trip, Trips, TripsSettings

SHOWS_FOOD = 10  # % in a feeder: it "shows food"
EFFORT = 1


@dataclass(frozen=True)
class SitterItem:
    key: str  # "Dog|Walk, morning and evening"
    what: str
    done: bool
    by_device: bool


@dataclass(frozen=True)
class SitterColumn:
    animal: str
    items: tuple[SitterItem, ...]


@dataclass(frozen=True)
class AwayScreen:
    back: str  # "Back Sunday"
    home: tuple[str, ...]  # how the house is, a line each
    sitter: tuple[SitterColumn, ...]  # empty: no checklist now
    coming_home: bool  # the day they're back: the wall's alerts are on again


class TripWall:
    def __init__(
        self, services: Services, trips: Trips, ready: TripReady, supplies: TripSupplies
    ) -> None:
        self.services = services
        self.trips = trips
        self.ready = ready
        self.supplies = supplies
        self.db = services.store.db

    def install(self) -> None:
        self.trips.wall_screen = self.screen
        self.trips.sitter_tap = self.tap
        self.trips.on_change.append(self.changed)
        self.trips.on_tick.append(self.tick)
        self.trips.morning_lines.append(self.morning_line)
        self.trips.show_lines.append(self.show_line)

    def settings(self) -> TripsSettings:
        return self.services.store.household(TripsSettings)

    # ----- the list ----------------------------------------------------------------------

    def items(self, trip: Trip) -> list[tuple[str, str, str]]:
        """(key, animal, what) for the animals at home this trip."""
        home = set(self.trips.animals_home(trip))
        found = []
        for line in self.settings().sitter_list:
            animal, _, what = (p.strip() for p in line.partition("|"))
            if animal in home:
                found.append((f"{animal}|{what}", animal, what))
        return found

    def ticked(self, trip: Trip, day: date) -> dict[str, bool]:
        """Today's ticks: key → by a device."""
        rows = self.db.query(
            "SELECT item, by_device FROM sitter_ticks WHERE trip_id = ? AND day = ?",
            (trip.id, day.isoformat()),
        )
        return {r["item"]: bool(r["by_device"]) for r in rows}

    def sitter_day(self, now: datetime) -> bool:
        settings = self.settings()
        hour = now.astimezone(self.trips.tz()).hour
        return settings.sitter_from <= hour < settings.sitter_until

    # ----- the screen --------------------------------------------------------------------

    def screen(self, now: datetime) -> AwayScreen | None:
        trip = self.trips.away_trip(now)
        if trip is None or not trip.empty_house:
            return None
        today = now.astimezone(self.trips.tz()).date()
        back = "Back today" if trip.back_on == today else (
            "Back tomorrow" if trip.back_on == today + timedelta(days=1)
            else f"Back {trip.back_on:%A}"
        )  # fmt: skip
        home = tuple(f"{s.device[:1].upper()}{s.device[1:]}: {s.left_words()}"
                     for s in self.supplies.all())  # fmt: skip
        sitter: tuple[SitterColumn, ...] = ()
        if trip.sitter and self.sitter_day(now):
            ticks = self.ticked(trip, today)
            columns: dict[str, list[SitterItem]] = {}
            for key, animal, what in self.items(trip):
                item = SitterItem(key, what, key in ticks, ticks.get(key, False))
                columns.setdefault(animal, []).append(item)
            sitter = tuple(SitterColumn(a, tuple(i)) for a, i in columns.items())
        return AwayScreen(back, home, sitter, trip.back_on == today)

    def tap(self, key: str) -> bool:
        """The sitter ticks or unticks an item on the wall. Only items showing now: False
        for anything else (no edits, no other day)."""
        now = clock.now()
        trip = self.trips.away_trip(now)
        if trip is None or not trip.sitter or not self.sitter_day(now):
            return False
        if key not in {k for k, _, _ in self.items(trip)}:
            return False
        day = now.astimezone(self.trips.tz()).date().isoformat()
        if self.db.update(
            "DELETE FROM sitter_ticks WHERE trip_id = ? AND day = ? AND item = ?",
            (trip.id, day, key),
        ):
            return True
        self.db.execute(
            "INSERT INTO sitter_ticks (trip_id, day, item, by_device, at) VALUES (?, ?, ?, 0, ?)",
            (trip.id, day, key, to_utc_iso(now)),
        )
        return True

    # ----- devices tick, the evening's line ---------------------------------------------

    def confirmed(self, what: str) -> bool:
        words = what.lower()
        if "feeder" in words:
            food = [s for s in self.supplies.all() if s.what == "food"]
            return bool(food) and all(s.left is not None and s.left >= SHOWS_FOOD for s in food)
        if "litter" in words:
            box = self.services.maybe(keys.litter_box)
            return box is not None and box.cleaned_today()
        return False

    async def tick(self, trip: Trip, now: datetime) -> None:
        if not trip.sitter or self.trips.phase(trip, now) != "away" or not trip.empty_house:
            return
        today = now.astimezone(self.trips.tz()).date()
        if self.sitter_day(now):
            ticks = self.ticked(trip, today)
            for key, _, what in self.items(trip):
                if key not in ticks and self.confirmed(what):
                    self.db.execute(
                        "INSERT OR IGNORE INTO sitter_ticks (trip_id, day, item, by_device, at) "
                        "VALUES (?, ?, ?, 1, ?)",
                        (trip.id, today.isoformat(), key, to_utc_iso(now)),
                    )
            return
        if now.astimezone(self.trips.tz()).hour < self.settings().sitter_until:
            return  # the morning, before the sitter's day
        if not self.trips.done_once(trip, f"sitter-{today.isoformat()}"):
            return
        ticks = self.ticked(trip, today)
        still = [f"{what[:1].lower()}{what[1:]} ({animal.lower()})"
                 for key, animal, what in self.items(trip) if key not in ticks]  # fmt: skip
        if still:
            line = f"The sitter didn't tick on {today:%A}: {', '.join(still)}."
            for member_id in trip.going:
                self.db.execute(
                    "INSERT INTO trip_held (trip_id, member_id, line) VALUES (?, ?, ?)",
                    (trip.id, member_id, line),
                )

    def morning_line(self, member: Member, day: date) -> str | None:
        trip = self.trips.away(member, max(clock.now(), datetime.combine(
            day, datetime.min.time(), self.trips.tz()) + timedelta(hours=9)))  # fmt: skip
        if trip is None or not trip.sitter:
            return None
        yesterday = day - timedelta(days=1)
        if yesterday < trip.leaves_on:
            return None
        items = self.items(trip)
        done = len(set(self.ticked(trip, yesterday)) & {k for k, _, _ in items})
        return f"The sitter ticked {done} of {len(items)} yesterday."

    # ----- animals staying elsewhere ----------------------------------------------------

    async def changed(self, trip: Trip, now: datetime) -> None:
        board = self.ready.board
        if board is None or not trip.live:
            return
        home = set(self.trips.animals_home(trip))
        by = self.ready.on_behalf_of(trip)
        for animal in self.trips.animals():
            name = animal.lower()
            for key, title, due in (
                (f"animal-dropoff-{animal}", f"Drop off the {name}",
                 max(trip.leaves_on, self.trips.today())),
                (f"landing-pickup-{animal}", f"Pick up the {name}", trip.back_on),
            ):  # fmt: skip
                row = self.db.one(
                    "SELECT * FROM trip_items WHERE trip_id = ? AND key = ?", (trip.id, key)
                )
                if animal in home:
                    if row is not None:
                        await self.ready.close_task(board, row, by)
                        self.db.execute(
                            "DELETE FROM trip_items WHERE trip_id = ? AND key = ?", (trip.id, key)
                        )
                    continue
                if row is not None:
                    task = board.get(int(row["task_id"]))
                    if task.status in ("open", "snoozed") and task.due_on != due:
                        await board.reschedule(task.id, due)
                    continue
                assignment = board.matcher.roomiest("errand", EFFORT)
                task = await board.create(by, title, "errand", EFFORT, due, assignment=assignment)
                self.db.execute(
                    "INSERT INTO trip_items (trip_id, key, member_id, task_id, note, made_at) "
                    "VALUES (?, ?, NULL, ?, '', ?)",
                    (trip.id, key, task.id, to_utc_iso(clock.now())),
                )

    def show_line(self, trip: Trip, member: Member) -> str | None:
        animals = self.trips.animals()
        if not animals:
            return None
        home = self.trips.animals_home(trip)
        away = [a.lower() for a in animals if a not in home]
        if not away and not trip.sitter:
            return None
        parts = []
        if trip.sitter:
            parts.append(f"A sitter's coming for the {', '.join(a.lower() for a in home)}."
                         if home else "A sitter's coming.")  # fmt: skip
        if away:
            parts.append(f"Staying elsewhere: the {' and the '.join(away)}.")
        return " ".join(parts)
