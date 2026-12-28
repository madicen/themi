"""VA3: getting ready for a trip. A household template becomes each trip's readiness list.

The template is a household setting, one item a line, `what | who | when | only if |
checked by` (the plan's "Getting ready"):

- who: `each` (one for each person going), `either` (whoever has the most room,
  `Matcher.roomiest`), `Themi` (nobody: Themi checks it on leaving day, VA5), or a name.
- when: `leaving day`, `day before`, `N days before`, or `packing` (a packing list item).
- only if: empty, or `empty house`, `sitter`, `N+ nights`, `drive`, `fly`, or a condition a
  part works out from the house (VA4's `sani won't last`, `granules due`; VA6's `fridge
  food`). A condition can also say a line about it ("about 9 cleans left at 3 a day"),
  shown with the task.
- checked by: devices that can tick it (VA5), comma-separated.

From the start of getting ready (`ready_days` before leaving), the house jobs are tasks on
the trip, due counted back from leaving (never in the past), with owners, nudges and a place
on the wall like any chore. Each person going gets a personal list "Packing for <trip>",
from the packing items, then one "add these?" (staged, as any item Themi infers) of
suggestions from the trip: glamping extras, the weather, chargers. Changed dates move the
tasks; a cancelled trip takes them away quietly; a condition that stops holding (the
cartridge was changed) closes its task. Once they've left, what's still open is closed: it
no longer matters.

From getting ready to leaving day, each person going gets one line in their morning message:
"The trip on Thursday: 6 of 11 ready. Today: fill all the feeders (either of you)."
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from themi import clock
from themi.accounts import Member
from themi.accounts.together import together
from themi.core.services import Services
from themi.localtime import to_utc_iso
from themi.standard.tasks import Task, TaskBoard
from themi_home import keys
from themi_home.trip_template import Item, parse_template
from themi_home.trips import Trip, Trips, day_words

log = logging.getLogger(__name__)

KIND, EFFORT = "physical", 1
GLAMPING = re.compile(r"glamp|camp|cabin|tent|yurt|hik", re.I)


@dataclass(frozen=True)
class Need:
    """Whether a conditional item is needed for this trip, and a line about why."""

    yes: bool
    words: str = ""


Condition = Callable[[Trip], Need]


class TripReady:
    def __init__(self, services: Services, trips: Trips) -> None:
        self.services = services
        self.trips = trips
        self.db = services.store.db
        # VA4, VA6: conditions worked out from the house, by their words in "only if".
        self.conditions: dict[str, Condition] = {}
        # VA8: more packing suggestions (the destination's weather).
        self.suggestion_sources: list[Callable[[Trip], list[str]]] = []

    def install(self) -> None:
        self.services.provide(keys.trip_ready, self)
        self.trips.on_change.append(self.changed)
        self.trips.on_tick.append(self.tick)
        self.trips.on_start.append(self.started)
        self.trips.show_lines.append(self.show_line)
        self.trips.morning_lines.append(self.morning_line)
        board = self.board
        if board is not None:
            board.details.append(self._detail)

    @property
    def board(self) -> TaskBoard | None:
        return self.services.maybe(keys.taskboard)

    def template(self) -> list[Item]:
        from themi_home.trips import TripsSettings

        return parse_template(self.services.store.household(TripsSettings).template)

    # ----- which items a trip needs ------------------------------------------------------

    def need(self, trip: Trip, item: Item) -> Need:
        rule = item.only_if
        if not rule:
            return Need(True)
        if rule == "empty house":
            return Need(trip.empty_house)
        if rule == "sitter":
            return Need(trip.sitter)
        if rule in ("drive", "fly"):
            return Need(trip.getting_there == rule)
        if found := re.fullmatch(r"(\d+)\+? nights?", rule):
            return Need(trip.nights >= int(found.group(1)))
        condition = self.conditions.get(rule)
        if condition is None:
            return Need(False)  # a condition no part works out here (no litter box)
        try:
            return condition(trip)
        except Exception:
            log.exception("The trip condition %r failed", rule)
            return Need(False)

    def due(self, trip: Trip, item: Item) -> date:
        assert item.days_before is not None
        return max(trip.leaves_on - timedelta(days=item.days_before), self.trips.today())

    def owners(self, trip: Trip, item: Item) -> list[Member | None]:
        """Whose task each copy is: a person, or None for whoever has the most room."""
        members = [m for m in self.services.store.list_members() if m.id in trip.going]
        if item.who == "each":
            return list(members)
        if item.who == "either":
            return [None]
        named = [m for m in self.services.store.list_members()
                 if m.name.lower().startswith(item.who)]  # fmt: skip
        return [named[0]] if named else [None]

    # ----- the trip changes --------------------------------------------------------------

    async def changed(self, trip: Trip, now: datetime) -> None:
        if trip.status == "cancelled":
            await self.take_away(trip)
            return
        if self.trips.phase(trip, now) in ("getting_ready", "leaving"):
            await self.build(trip)

    async def tick(self, trip: Trip, now: datetime) -> None:
        if self.trips.phase(trip, now) in ("getting_ready", "leaving"):
            await self.build(trip)

    async def build(self, trip: Trip) -> int:
        """Make the tasks the trip needs that aren't there yet, move those whose day changed,
        close those no longer needed. Packing lists once. Returns how many tasks were made."""
        board = self.board
        if board is None:
            return 0
        by = self.on_behalf_of(trip)
        made = 0
        for item in self.template():
            if item.who == "themi":
                continue
            if item.packing:
                continue
            need = self.need(trip, item)
            rows = self.item_rows(trip, item)
            if not need.yes:
                for row in rows:  # a refill done (VA4): done; else no longer wanted
                    await self.close_task(board, row, by, done=item.only_if in self.conditions)
                continue
            due = self.due(trip, item)
            for owner in self.owners(trip, item):
                owner_id = owner.id if owner else None
                row = next((r for r in rows if r["member_id"] == owner_id), None)
                if row is not None:
                    self.db.execute(
                        "UPDATE trip_items SET note = ? WHERE trip_id = ? AND key = ? "
                        "AND member_id IS ?",
                        (need.words, trip.id, item.key, owner_id),
                    )
                    task = board.get(int(str(row["task_id"])))
                    if task.status in ("open", "snoozed") and task.due_on != due:
                        await board.reschedule(task.id, due)
                    continue
                assignment = None if owner else board.matcher.roomiest(KIND, EFFORT)
                task_id = self.db.execute(
                    "INSERT INTO trip_items (trip_id, key, member_id, note, made_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (trip.id, item.key, owner_id, need.words, to_utc_iso(clock.now())),
                )
                task = await board.create(
                    by,
                    item.title(trip),
                    KIND,
                    EFFORT,
                    due,
                    assignee=owner,
                    assignment=assignment,
                )
                self.db.execute(
                    "UPDATE trip_items SET task_id = ? WHERE rowid = ?", (task.id, task_id)
                )
                made += 1
        await self.packing(trip)
        return made

    async def started(self, trip: Trip, now: datetime) -> None:
        """They've left: what's still open on the readiness list no longer matters."""
        await self.take_away(trip, landing_too=False)

    async def take_away(self, trip: Trip, *, landing_too: bool = True) -> None:
        """Close the trip's open tasks; once they've left, not those for coming home."""
        board = self.board
        by = self.on_behalf_of(trip)
        if board is None:
            return
        for row in self.db.query("SELECT * FROM trip_items WHERE trip_id = ?", (trip.id,)):
            if landing_too or not str(row["key"]).startswith("landing-"):
                await self.close_task(board, row, by)

    async def close_task(
        self, board: TaskBoard, row: dict[str, object], by: Member, *, done: bool = False
    ) -> None:
        if row["task_id"] is None:
            return
        task = board.get(int(str(row["task_id"])))
        if task.status not in ("open", "snoozed"):
            return
        if done and task.assignee is not None:  # the device says it's sorted: not who did it
            owner = self.services.store.get_member(task.assignee)
            await board.complete(task.id, owner, credited=False)
        else:
            await board.cancel(task.id, by)

    def item_rows(self, trip: Trip, item: Item) -> list[dict[str, object]]:
        return self.db.query(
            "SELECT rowid, * FROM trip_items WHERE trip_id = ? AND key = ? AND task_id IS NOT NULL",
            (trip.id, item.key),
        )

    def on_behalf_of(self, trip: Trip) -> Member:
        members = self.services.store.list_members()
        return next((m for m in members if m.id == trip.made_by), members[0])

    def tasks(self, trip: Trip) -> list[Task]:
        board = self.board
        if board is None:
            return []
        rows = self.db.query(
            "SELECT task_id FROM trip_items WHERE trip_id = ? AND task_id IS NOT NULL "
            "AND key NOT LIKE 'landing-%' ORDER BY rowid",  # VA7's are for coming home
            (trip.id,),
        )
        found = [board.get(r["task_id"]) for r in rows]
        return [t for t in found if t.status != "cancelled"]

    def trip_of(self, task_id: int) -> tuple[Trip, str] | None:
        row = self.db.one("SELECT trip_id, key FROM trip_items WHERE task_id = ?", (task_id,))
        if row is None:
            return None
        trip = self.trips.get(row["trip_id"])
        return (trip, row["key"]) if trip is not None else None

    def _detail(self, task: Task) -> str | None:
        row = self.db.one("SELECT note FROM trip_items WHERE task_id = ?", (task.id,))
        return str(row["note"]) if row and row["note"] else None

    # ----- packing ----------------------------------------------------------------------

    def packing_name(self, trip: Trip) -> str:
        return f"Packing for {trip.name}"[:60]

    async def packing(self, trip: Trip) -> None:
        lists = self.services.maybe(keys.lists)
        if lists is None:
            return
        items = [i for i in self.template() if i.packing and self.need(trip, i).yes]
        for member in self.services.store.list_members():
            if member.id not in trip.going or not self.trips.done_once(
                trip, f"packing-{member.id}"
            ):
                continue
            mine = [i.title(trip) for i in items if i.who == "each" or
                    member.name.lower().startswith(i.who)]  # fmt: skip
            name = self.packing_name(trip)
            try:
                found = next(
                    (nl for nl in lists.visible(member) if nl.name == name and nl.owner_id), None
                )
                nl = found or lists.create(member, name, personal=True)
                if mine:
                    lists.add(nl, mine, member)
            except Exception:
                log.exception("Couldn't make %s's packing list", member.name)
                continue
            extras = [x for x in self.suggestions(trip) if x not in mine]
            if extras:
                await self.offer_for_list(member, nl.id, nl.name, extras)

    def suggestions(self, trip: Trip) -> list[str]:
        """Things worth packing that Themi isn't sure of, from the trip: offered, not added."""
        found = ["Laptop and charger", "Battery pack and cables"]
        if GLAMPING.search(f"{trip.name} {trip.destination}"):
            found += ["Warm layers for cold nights", "Headlamp or flashlight", "Comfortable shoes"]
        if trip.nights >= 3:
            found.append("A bag for dirty laundry")
        if trip.getting_there == "drive":
            found.append("Snacks and water for the drive")
        for source in self.suggestion_sources:
            found += [x for x in source(trip) if x not in found]
        return found

    async def offer_for_list(
        self, member: Member, list_id: int, name: str, items: list[str]
    ) -> None:
        from themi.standard.lists import ADD_CATEGORY, ADD_EXECUTOR

        words = ", ".join(items[:-1]) + f" and {items[-1]}" if len(items) > 1 else items[0]
        await self.services.autonomy.stage(
            ADD_CATEGORY,
            member,
            f"{words[:1].upper()}{words[1:]} for {name}",
            {"list_id": list_id, "items": items, "under": None},
            ADD_EXECUTOR,
        )

    # ----- words ------------------------------------------------------------------------

    def counts(self, trip: Trip) -> tuple[int, int]:
        tasks = self.tasks(trip)
        return sum(t.status == "done" for t in tasks), len(tasks)

    def today_words(self, trip: Trip, member: Member, day: date) -> list[str]:
        """Today's open jobs, with whose: '(either of you)', '(yours)', '(Erin's)'."""
        out = []
        members = {m.id: m for m in self.services.store.list_members()}
        anyone = together(self.services.store).any_of_you
        for task in self.tasks(trip):
            if task.status not in ("open", "snoozed") or task.due_on is None or task.due_on > day:
                continue
            row = self.db.one("SELECT member_id FROM trip_items WHERE task_id = ?", (task.id,))
            if row is not None and row["member_id"] is None:
                whose = anyone
            elif task.assignee == member.id:
                whose = "yours"
            else:
                other = members.get(task.assignee or 0)
                whose = f"{other.name}'s" if other else anyone
            title = task.title[:1].lower() + task.title[1:]
            out.append(f"{title} ({whose})")
        return out

    def morning_line(self, member: Member, day: date) -> str | None:
        trip = self.trips.current()
        if trip is None or member.id not in trip.going:
            return None
        if self.trips.phase(trip) not in ("getting_ready", "leaving"):
            return None
        done, total = self.counts(trip)
        if total == 0:
            return None
        when = day_words(trip.leaves_on, day)
        name = trip.name[:1].upper() + trip.name[1:]
        line = f"{name} {'is ' if when in ('today', 'tomorrow') else 'on '}{when}: "
        line += f"{done} of {total} ready."
        today = self.today_words(trip, member, day)
        if today:
            line += " Today: " + "; ".join(today) + "."
        return line

    def show_line(self, trip: Trip, member: Member) -> str | None:
        done, total = self.counts(trip)
        if total == 0:
            phase = self.trips.phase(trip)
            if phase == "planned":
                days = self.trips.ready_days()
                return f"The readiness list starts {days} day{'s' if days != 1 else ''} before."
            return None
        board = self.board
        assert board is not None
        members = {m.id: m.name for m in self.services.store.list_members()}
        lines = [f"Ready: {done} of {total}."]
        for task in self.tasks(trip):
            if task.status in ("open", "snoozed"):
                who = members.get(task.assignee or 0, "")
                when = day_words(task.due_on, self.trips.today()) if task.due_on else ""
                lines.append(f"- {task.title} ({who}, {when})")
        return "\n".join(lines)
