"""VA2: away mode. While the household is away, home chores go quiet, and nothing is lost.

From the moment they leave until they're home, each person going gets a `trip` pause
(`themi.channels.pauses`): the kinds only someone at home could see to (laundry, the
feeders running low, task nudges, meal reminders) and check-ins about days they aren't
having wait in the outbox. They aren't sent one by one at the end: what still matters then
is taken back and said in the welcome-home message (VA7), and what no longer matters (a
habit check-in for a day gone by, a chore since done) is dropped.

- Skipped: with the house empty, a repeating hands-on chore or errand whose round falls in
  the trip moves to the second day back (`skip_round`), so nothing is overdue the moment
  they're home and the landing day stays light. Nothing is recorded as missed.
- Habits and routines: their check-ins wait, and are dropped at the end unsent, so a trip
  day is neither done nor ignored: no streak breaks, no habit is retired for it.
- Still said: what needs someone now goes out whatever the pause, as urgent. The fridge's
  door and its going quiet are already urgent. The feeders and the litter box ask
  `house_empty` and, with nobody home, send a pet's missed meal or a box that can't wash as
  urgent, saying nobody's home.
- Energy: each person going is in the `away` state from leaving until home: capacity as
  usual, but those days teach the baseline nothing.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta

from themi.accounts import Member
from themi.channels import kinds
from themi.channels.pauses import PauseBook
from themi.core.services import Services
from themi_home import keys
from themi_home.trips import Trip, Trips

log = logging.getLogger(__name__)

TOPIC = "trip"
HOME_KINDS = ("physical", "errand")  # task kinds only someone at home can do
# Held kinds that are about the days they're away: dropped at the end, never said again.
STALE = frozenset({
    "habit", "routine", "review", "meal", "task_summary", "fridge_check", "recipes",
    "child.cue", "child.job_slip",  # AR9a: about a day that's gone
})  # fmt: skip
TASK_KEY = re.compile(r"^task-(\d+)-")


class TripAway:
    def __init__(self, services: Services, trips: Trips) -> None:
        self.services = services
        self.trips = trips
        self.db = services.store.db
        self.pauses = PauseBook(self.db)

    def install(self) -> None:
        self.trips.on_start.append(self.start)
        self.trips.on_change.append(self.changed)
        self.trips.on_end.append(self.end)

    def _going(self, trip: Trip) -> list[Member]:
        members = self.services.store.list_members()
        return [m for m in members if m.id in trip.going]

    # ----- the trip starts --------------------------------------------------------------

    async def start(self, trip: Trip, now: datetime) -> None:
        until = self.trips.home(trip)
        for member in self._going(trip):
            self.pauses.resume(member, TOPIC)
            self.pauses.pause(member, TOPIC, until)
            self.services.energy.state(member, "away", True, until=until, reason="a trip")
        if trip.empty_house:
            await self.skip_chores(trip)

    async def skip_chores(self, trip: Trip) -> int:
        """Repeating hands-on chores and errands due during the trip move to the second
        day back. Returns how many moved."""
        board = self.services.maybe(keys.taskboard)
        by = self._by(trip)
        if board is None or by is None:
            return 0
        to = trip.back_on + timedelta(days=2)
        moved = 0
        for row in self.db.query(
            "SELECT id FROM tasks WHERE repeat IS NOT NULL AND status IN ('open', 'snoozed') "
            f"AND kind IN ({', '.join('?' * len(HOME_KINDS))}) AND due_on IS NOT NULL "
            "AND due_on <= ?",
            (*HOME_KINDS, (trip.back_on + timedelta(days=1)).isoformat()),
        ):
            task = board.get(row["id"])
            if task.due_on is None or task.due_on < trip.leaves_on:
                continue
            try:
                await board.skip_round(task.id, by, to)
                moved += 1
            except ValueError:
                log.info("Couldn't move task %s past the trip", task.id)
        return moved

    def _by(self, trip: Trip) -> Member | None:
        members = self.services.store.list_members()
        return next((m for m in members if m.id == trip.made_by), members[0] if members else None)

    # ----- dates moved, or called off ----------------------------------------------------

    async def changed(self, trip: Trip, now: datetime) -> None:
        if trip.started_at is None or trip.status == "ended":
            return
        members = self.services.store.list_members()
        if trip.status == "cancelled":
            for member in members:
                self.pauses.resume(member, TOPIC)
                self.services.energy.state(member, "away", False)
            return
        until = self.trips.home(trip)
        for member in members:
            self.pauses.resume(member, TOPIC)
            if member.id in trip.going:
                self.pauses.pause(member, TOPIC, until)
                self.services.energy.state(member, "away", True, until=until, reason="a trip")
            else:
                self.services.energy.state(member, "away", False)

    # ----- they're home ------------------------------------------------------------------

    async def end(self, trip: Trip, now: datetime) -> None:
        """Take back what waited, keep the lines that still matter for the welcome home,
        then lift the pause."""
        for member in self._going(trip):
            for line in self.take_held(member):
                self.db.execute(
                    "INSERT INTO trip_held (trip_id, member_id, line) VALUES (?, ?, ?)",
                    (trip.id, member.id, line),
                )
            self.pauses.resume(member, TOPIC)
            self.services.energy.state(member, "away", False)

    def take_held(self, member: Member) -> list[str]:
        """The trip's held messages to this person, withdrawn; a line for each that still
        matters (a chore still open, a device still asking), none for the rest."""
        board = self.services.maybe(keys.taskboard)
        lines: list[str] = []
        for row in self.services.outbox.take_back(member, set(kinds.held_by(TOPIC))):
            if row["kind"] in STALE:
                continue
            found = TASK_KEY.match(str(row.get("dedupe_key") or ""))
            if found and board is not None:
                try:
                    if board.get(int(found.group(1))).status not in ("open", "snoozed"):
                        continue  # sorted while they were away
                except Exception:
                    continue
            line = first_sentence(str(row["text"]))
            if line and line not in lines:
                lines.append(line)
        return lines

    def held_lines(self, trip: Trip, member: Member) -> list[str]:
        rows = self.db.query(
            "SELECT line FROM trip_held WHERE trip_id = ? AND member_id = ? ORDER BY rowid",
            (trip.id, member.id),
        )
        return [r["line"] for r in rows]


def first_sentence(text: str) -> str:
    """A held message's first line, its first sentence: what it was about."""
    line = next((x.strip() for x in text.splitlines() if x.strip()), "")
    found = re.match(r"(.+?[.!?])(?:\s|$)", line)
    return (found.group(1) if found else line)[:160]
