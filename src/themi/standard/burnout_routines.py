"""Burnout mode's routines (BO6b, the burnout mode audit): the short version, and the steps
the plan (BO6a) hands on.

- While someone rests, a routine's steps are the ones their plan keeps (`short`, `me`), and any
  medicine. The rest are left out; nothing is ticked or removed.
- A step the plan gives the partner is in the partner's own routine for that part of the day:
  the one of the same name, else one going on when it starts. A tick there is the step's own, for
  the day. Without such a routine it's a chore of theirs for the day. Nobody to have it, or a
  partner who said it's too much: it's in the short version instead, so it isn't lost.

It's all in what `Routines.today_items` shows, so a shared display, the night's last call, the
evening check and chat agree. The short version lasts through the first week of coming back (BO7).
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING, Any

from themi.accounts import Member, NotFound
from themi.core import keys
from themi.standard.routines import Item, Routine, Routines
from themi.standard.tasks import is_medicine

if TYPE_CHECKING:
    from themi.standard.burnout import Burnout


class Steps:
    def __init__(self, burnout: Burnout) -> None:
        self.burnout = burnout
        self.services = burnout.services
        self.board = burnout.board
        self.db = burnout.db

    def install(self) -> None:
        if self.routines is not None:
            self.routines.shown_as.append(self._shown)
            self.routines.tick_listeners.append(self._ticked)

    @property
    def routines(self) -> Routines | None:
        return self.services.maybe(keys.routines)

    # ----- what a routine shows -----------------------------------------------------------

    def _shown(self, routine: Routine, day: date, items: list[Item]) -> list[Item]:
        member = self.services.store.get_member(routine.member_id)
        # BO7: and in the first week of coming back
        if self.burnout.current(member) is not None or self.burnout.easing.first_week(member):
            with_someone = {int(r["item_id"]) for r in self._carried() if self._has_it(r)}
            return [i for i in items if self._kept(member, routine, i, with_someone)]
        mine = [r for r in self._carried() if r["to_member"] == member.id and self._has_it(r)]
        return [*items, *(i for i in self._here(mine, routine) if i.applies(day))]

    def _kept(self, member: Member, routine: Routine, item: Item, elsewhere: set[int]) -> bool:
        if is_medicine(item.title):
            return True
        line = self.burnout.plan.line_for(member, item.title, f"{routine.name} routine")
        if line is None or line.part == "rest":
            return False
        return line.part != "partner" or item.id not in elsewhere

    def _carried(self) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT s.* FROM burnout_steps s JOIN burnout b ON b.id = s.burnout_id "
            "WHERE b.ended_at IS NULL ORDER BY s.item_id"
        )

    def _has_it(self, row: dict[str, Any]) -> bool:
        """Whether the partner still does: not once they said no, or rest too."""
        other = self.services.store.get_member(row["to_member"])
        return row["answer"] != "much" and self.burnout.current(other) is None

    def _here(self, rows: list[dict[str, Any]], routine: Routine) -> list[Item]:
        """The steps handed on that belong in this one of the partner's routines."""
        assert self.routines is not None
        found = []
        for row in rows:
            item = self.routines.item(row["item_id"])
            if item is not None and self._place(item, row["to_member"]) == routine.id:
                found.append(item)
        return found

    def _place(self, item: Item, member_id: int) -> int | None:
        """The partner's routine for that part of the day."""
        assert self.routines is not None
        came = self.routines.get(item.routine_id)
        theirs = self.routines.of(self.services.store.get_member(member_id))
        same = [r for r in theirs if r.name.lower() == came.name.lower()]
        during = [
            r
            for r in theirs
            if r.starts <= came.starts and (r.ends is None or came.starts < r.ends)
        ]
        return next((r.id for r in [*same, *during]), None)

    # ----- handing on ---------------------------------------------------------------------

    def hand_on(self, row: dict[str, Any], member: Member, other: Member) -> None:
        """Every step the plan gives the partner, once this time. With no routine for it, it's
        a chore for each day it's on."""
        if self.routines is None:
            return
        for routine in self.routines.of(member):
            for item in self.routines.items(routine):
                line = self.burnout.plan.line_for(member, item.title, f"{routine.name} routine")
                if line is not None and line.part == "partner" and not is_medicine(item.title):
                    self.db.execute(
                        "INSERT OR IGNORE INTO burnout_steps (burnout_id, item_id, to_member) "
                        "VALUES (?, ?, ?)",
                        (row["id"], item.id, other.id),
                    )

    async def chores(self, row: dict[str, Any], other: Member) -> None:
        """Today's chore for each step the partner has no routine for."""
        if self.routines is None:
            return
        today = self.routines.today(other)
        for step in self._carried():
            if (
                step["burnout_id"] != row["id"]
                or step["to_member"] != other.id
                or not self._has_it(step)
                or step["task_day"] == today.isoformat()
            ):
                continue
            item = self.routines.item(step["item_id"])
            if item is None or self._place(item, other.id) is not None:
                continue
            await self._drop(step)
            if not item.applies(today) or self.routines.ticked(item, today):
                continue
            task = await self.board.create(
                other, item.title, "physical", 1, today, assignee=other, nudge=False
            )
            self.db.execute(
                "UPDATE burnout_steps SET task_day = ?, task_id = ? "
                "WHERE burnout_id = ? AND item_id = ?",
                (today.isoformat(), task.id, row["id"], item.id),
            )

    async def _drop(self, step: dict[str, Any]) -> None:
        """An earlier day's chore for it, still open, goes: the day is over."""
        if step["task_id"] is None:
            return
        try:
            task = self.board.get(step["task_id"])
        except NotFound:
            return
        if task.status in ("open", "snoozed"):
            await self.board.cancel(task.id, self.services.store.get_member(step["to_member"]))

    def new_for(self, row: dict[str, Any], other: Member) -> list[str]:
        """The titles of what's in the partner's day now, for their first message."""
        if self.routines is None:
            return []
        found = (
            self.routines.item(s["item_id"])
            for s in self._carried()
            if s["burnout_id"] == row["id"] and s["to_member"] == other.id and self._has_it(s)
        )
        return list(dict.fromkeys(i.title for i in found if i is not None))

    async def too_much(self, other: Member) -> None:
        """The partner said no: they're back where they were, in the short version."""
        for step in self._carried():
            if step["to_member"] == other.id and step["answer"] != "much":
                self.db.execute(
                    "UPDATE burnout_steps SET answer = 'much' WHERE burnout_id = ? AND item_id = ?",
                    (step["burnout_id"], step["item_id"]),
                )
                await self._drop(step)

    async def back(self, burnout_id: int) -> None:
        """It ended: a day's chore made for a step goes, and the steps are theirs again."""
        for step in self.db.query(
            "SELECT * FROM burnout_steps WHERE burnout_id = ?", (burnout_id,)
        ):
            await self._drop(step)

    async def _ticked(self, item: Item, day: date) -> None:
        """Ticked by anyone, the partner's chore for it that day is done with too."""
        for step in self._carried():
            if step["item_id"] == item.id and step["task_day"] == day.isoformat():
                await self._drop(step)
