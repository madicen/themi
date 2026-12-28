"""BO10: "Up for something?" on a shared display, for someone in burnout mode (Michael, 2026-12-22).

Their column has a card that offers one thing, only when they ask: the lightest of what they
have that the column isn't already showing (`pool`). "Something else" goes on to the next, and
after the last starts again. "Not now" puts the card back and leaves no trace. A tick is the
task's own, through the display's tap; the card then says it's done for an hour (`DONE_SHOWN`).

What's offered today is kept in `burnout_offers`, so the frame and the phone agree. Nothing about
it is read as energy or capacity, or told to anyone: passing one by isn't declining it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING, ClassVar

from themi import clock
from themi.accounts import Member
from themi.localtime import to_utc_iso
from themi.standard.tasks import Task

if TYPE_CHECKING:
    from themi.standard.burnout import Burnout

DONE_SHOWN = timedelta(hours=1)
FAR = date.max

# The card's words (BO10, for Michael's approval). Nothing in them says why.
TITLE = "Up for something?"
ASKING = "Only if you'd like"
SHOWING = "Here it is"
DONE = "Done"
SHOW = "Show me one"
OTHER = "Something else"
NOT_NOW = "Not now"
ANOTHER = "Another, if you'd like"


@dataclass(frozen=True)
class Offer:
    """The card as it is now: `task` None while it only asks. Its words go with it, so the
    display needn't know the module."""

    title: ClassVar[str] = TITLE
    show: ClassVar[str] = SHOW
    other: ClassVar[str] = OTHER
    not_now: ClassVar[str] = NOT_NOW
    another: ClassVar[str] = ANOTHER

    task: Task | None = None
    done: bool = False
    short: str = ""  # the plan's smaller way to do it ("one load, unfolded")

    @property
    def sub(self) -> str:
        return DONE if self.done else SHOWING if self.task is not None else ASKING


class Offers:
    def __init__(self, burnout: Burnout) -> None:
        self.burnout = burnout
        self.board = burnout.board
        self.db = burnout.db

    def pool(self, member: Member) -> list[Task]:
        """What may be offered, lightest first: open, theirs alone, not a medicine, not what
        can't slip or is handed on, not already in their column; a chore only when a round is
        due. Least effort, then the soonest due, then the oldest."""
        burnout = self.burnout
        if burnout.current(member) is None:
            return []
        still, today = burnout.still_shown(member), self.board.today(member)
        concerns = {t.id for t in burnout.sorter.coverage(member).unowned}
        tasks = [
            t
            for t in self.board.open_for(member)
            if t.status == "open"
            and t.assignee == member.id
            and not (t.shared or t.either or t.medicine or t.off_displays)
            and t.id not in still
            and t.id not in concerns
            and (not t.repeats or (t.due_on is not None and t.due_on <= today))
        ]
        return sorted(tasks, key=lambda t: (t.effort, t.due_on or FAR, t.id))

    def _burnout_id(self, member: Member) -> int | None:
        row = self.burnout.current(member)
        return int(row["id"]) if row is not None else None

    def _today(self, member: Member) -> list[int]:
        """Today's offers, oldest first; earlier days' go."""
        burnout_id = self._burnout_id(member)
        if burnout_id is None:
            return []
        day = self.board.today(member).isoformat()
        self.db.execute(
            "DELETE FROM burnout_offers WHERE burnout_id = ? AND day != ?", (burnout_id, day)
        )
        rows = self.db.query(
            "SELECT task_id FROM burnout_offers WHERE burnout_id = ? ORDER BY id", (burnout_id,)
        )
        return [int(r["task_id"]) for r in rows]

    def card(self, member: Member) -> Offer | None:
        """The card for their column; None while they aren't resting, or with nothing to
        offer and nothing just done."""
        if self.burnout.current(member) is None:
            return None
        offered = self._today(member)
        if offered:
            task = self.board.get(offered[-1])
            done = {t.id for t, _ in self.board.done_lately(member, DONE_SHOWN, limit=50)}
            if task.id in done:
                return Offer(task, done=True)
            # F114a: only while it could still be offered. A repeating task is always open, so
            # its next round, not due yet, was shown an hour after this one was ticked.
            if task in self.pool(member):
                return Offer(task, short=self.burnout.short_for(task))
        return Offer() if self.pool(member) else None

    def show(self, member: Member) -> Task | None:
        """[Show me one], [Something else] and [Another]: the next of the pool not offered
        today; after the last, the first again."""
        burnout_id = self._burnout_id(member)
        pool = self.pool(member)
        if burnout_id is None or not pool:
            return None
        offered = set(self._today(member))
        task = next((t for t in pool if t.id not in offered), None)
        if task is None:  # round again
            self.db.execute("DELETE FROM burnout_offers WHERE burnout_id = ?", (burnout_id,))
            task = pool[0]
        self.db.execute(
            "INSERT INTO burnout_offers (burnout_id, task_id, day, offered_at) VALUES (?, ?, ?, ?)",
            (burnout_id, task.id, self.board.today(member).isoformat(), to_utc_iso(clock.now())),
        )
        return task

    def not_now(self, member: Member) -> None:
        """[Not now]: back as it was, with no trace of what was offered."""
        burnout_id = self._burnout_id(member)
        if burnout_id is not None:
            self.db.execute("DELETE FROM burnout_offers WHERE burnout_id = ?", (burnout_id,))

    def offered(self, member: Member, task_id: int) -> bool:
        """Whether it's the one on the card now: a tick on the card is only for that."""
        card = self.card(member)
        return card is not None and card.task is not None and card.task.id == task_id
