"""Letting go in burnout mode, and coming back from it (BO7, the burnout mode audit).

While it's on, nothing piles up: a round of a chore that passes undone is let go (not missed,
not owed), and a task that can wait loses its date once that's past (kept in `burnout_dates`).

Coming back takes two weeks (`LASTS`). In the first one task a day is brought up at most, in the
second two (`A_DAY`), the lightest first, with a way to leave it. What can't slip, medicines,
anything with a time and whatever they've added since come as usual. The rest is listed when they
ask, and kept off what's shown until then. "Give me everything back" ends it. It isn't a state:
the energy model isn't told.

What the partner has that's due within it stays with them, unless they'd rather not. One that was
on for less than a day (`BRIEF`) was a try: everything goes back as it was.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.accounts import Member, NotFound
from themi.channels.events import Button, InboundEvent
from themi.channels.kinds import COMPANY, MessageKind, held_by
from themi.channels.outbox import Priority
from themi.localtime import to_utc_iso
from themi.standard.tasks import Task

if TYPE_CHECKING:
    from themi.standard.burnout import Burnout

log = logging.getLogger(__name__)

KIND = "burnout_easing"
KINDS = (
    MessageKind(
        KIND, "capacity_half", held_by=("tasks", *COMPANY, "burnout", "trip"), private=True
    ),
)
LASTS = timedelta(days=14)
FIRST_WEEK = timedelta(days=7)
A_DAY = (1, 2)  # task nudges a day, in the first week and the second
SAY_AT = (time(10), time(14))  # from when the day's first and second go
SAY_UNTIL = time(18)
BRIEF = timedelta(days=1)
AFTER_ASKING = timedelta(minutes=30)  # the answer comes alone
# Held in burnout mode and still wanted after it. Everything else held is taken back.
STILL_WANTED = {"approval", "rule", "email", "alignment", "expense", "expense_review"}
MOST_LISTED = 10

BRIEF_TEXT = "Burnout mode is off, and everything's as it was."
OFF_TEXT = "Burnout mode is off. {fresh}{open}"
NOTHING_PILED = "Nothing piled up: the chores start fresh"
FRESH = "The chores start fresh"  # when something with a real date is past it
OPEN_ONE = ", and one thing is still open whenever you'd like to see it."
OPEN_SOME = ", and {n} things are still open whenever you'd like to see them."
SHOW_TEXT = "Still open, in no hurry:\n{things}"
EASE_TEXT = "{title}: it's there if it suits today. It can stay put, too."
NOT_NOW_TEXT = "Okay. It stays put."
BACK_TEXT = "Okay. Everything's back as usual."
NOT_EASING_TEXT = "Everything's already as usual."
STAYS_TEXT = "{name}'s picking things up again, a little at a time."
STAYS_WITH_TEXT = "With you a while longer, if that's okay: {things}."
WENT_BACK_TEXT = "The rest has gone back to {name}."
KEEP_TEXT = "Thank you."
GAVE_BACK_TEXT = "They've gone back to {name}."
SIGNAL = (
    "They came out of burnout mode lately and are easing back: one or two small things a day "
    "are brought up. Don't bring up what else is waiting unless they ask, and say nothing "
    "about how last time went. 'Burnout' or 'again' on its own means start_burnout. "
    "'Give me everything back' is everything_back."
)
WORDS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")


class Easing:
    def __init__(self, burnout: Burnout) -> None:
        self.burnout = burnout
        self.services = burnout.services
        self.board = burnout.board
        self.db = burnout.db

    def install(self) -> None:
        self.board.own_nudges.append(self._quiet)
        self.board.kept_back.append(self.eased)
        self.board.let_go.append(self.lets_go)
        self.board.fresh_from.append(self._fresh_from)
        self.services.outbox.refreshers[KIND] = self._still_open

    # ----- while it's on ------------------------------------------------------------------

    def _usual(self, task: Task, member: Member) -> bool:
        """What comes as ever: a medicine, what can't slip, what the plan leaves with them."""
        return (
            task.medicine
            or self.burnout.sorter.cant_slip(task)
            or self.burnout.plan.stays(task, member)
        )

    def _whose(self, task: Task) -> Member | None:
        """The one person a task is, when they're resting or easing back."""
        if task.shared or task.either or task.assignee is None:
            return None
        member = self.services.store.get_member(task.assignee)
        on = self.burnout.current(member) is not None or self.current(member) is not None
        return member if on else None

    def lets_go(self, task: Task) -> bool:
        """The board's `let_go`: whether a round that passes undone leaves no trace."""
        whose = self._whose(task)
        return whose is not None and task.repeats and not self._usual(task, whose)

    def _fresh_from(self, task: Task) -> datetime | None:
        """The board's `fresh_from`: a chore's clocks start when their person came back."""
        if task.assignee is None:
            return None
        ended = self.db.scalar(
            "SELECT MAX(started_at) FROM burnout_easing WHERE member_id = ?", (task.assignee,)
        )
        return datetime.fromisoformat(ended) if ended else None

    async def drop_dates(self, member: Member) -> None:
        """A one-off that can wait, once its day is past, has no date any more."""
        today, now = self.board.today(), to_utc_iso(clock.now())
        for task in self.board.open_for(member):
            if (
                task.due_on is None
                or task.due_on >= today
                or task.repeats
                or task.check_in
                or self._whose(task) is None
                or self._usual(task, member)
                or not self.burnout.sorter.known(task)
            ):
                continue
            self.db.execute(
                "INSERT INTO burnout_dates (member_id, task_id, due_on, cleared_at) "
                "VALUES (?, ?, ?, ?)",
                (member.id, task.id, task.due_on.isoformat(), now),
            )
            await self.board.reschedule(task.id, None)

    async def _dates_back(self, member: Member, since: str) -> None:
        for row in self.db.query(
            "SELECT * FROM burnout_dates WHERE member_id = ? AND cleared_at >= ?",
            (member.id, since),
        ):
            if (task := self._open(row["task_id"])) is not None and task.due_on is None:
                await self.board.reschedule(task.id, date.fromisoformat(row["due_on"]))
        self.db.execute(
            "DELETE FROM burnout_dates WHERE member_id = ? AND cleared_at >= ?", (member.id, since)
        )

    def _open(self, task_id: int) -> Task | None:
        try:
            task = self.board.get(task_id)
        except NotFound:
            return None
        return task if task.status in ("open", "snoozed") else None

    # ----- it ends ------------------------------------------------------------------------

    async def begin(self, member: Member, row: dict[str, Any]) -> tuple[str, list[Button]]:
        """Burnout mode has just gone off: what they're told, and what stays with the partner."""
        now = clock.now()
        if now - datetime.fromisoformat(row["started_at"]) < BRIEF:
            await self._dates_back(member, row["started_at"])
            await self._hand_back(member, row, None)
            self.services.outbox.release_held(member)
            return BRIEF_TEXT, []
        easing_id = self.db.execute(
            "INSERT INTO burnout_easing (member_id, started_at) VALUES (?, ?)",
            (member.id, to_utc_iso(now)),
        )
        await self._hand_back(member, row, easing_id)
        self.services.outbox.take_back(member, set(held_by("burnout")) - STILL_WANTED)
        self.services.outbox.release_held(member)
        return self._ending(member)

    async def _hand_back(self, member: Member, row: dict[str, Any], easing_id: int | None) -> None:
        """What was handed on goes back, but for what's due within the easing."""
        until = self.board.today() + LASTS
        stays: dict[int, list[Task]] = {}
        gone: set[int] = set()
        for handed in self.db.query(
            "SELECT * FROM burnout_handoffs WHERE burnout_id = ? ORDER BY id", (row["id"],)
        ):
            task, to = self._open(handed["task_id"]), int(handed["to_member"])
            if task is None or task.assignee != to:
                continue
            other = self.services.store.get_member(to)
            keeps = (
                easing_id is not None
                and self.burnout.current(other) is None
                and (task.due_on is None or task.due_on <= until)
            )
            if not keeps:
                await self.board.reassign(task.id, member)
                gone.add(to)
                continue
            self.db.execute(
                "INSERT INTO burnout_stays (easing_id, task_id, to_member) VALUES (?, ?, ?)",
                (easing_id, task.id, to),
            )
            stays.setdefault(to, []).append(task)
        for to, tasks in stays.items():
            parts = [
                STAYS_TEXT.format(name=member.name),
                STAYS_WITH_TEXT.format(things="; ".join(t.title for t in tasks)),
                *([WENT_BACK_TEXT.format(name=member.name)] if to in gone else []),
            ]
            payload = {"tasks": [t.id for t in tasks], "easing": easing_id}
            await self.services.outbox.send(
                self.services.store.get_member(to),
                "\n\n".join(parts),
                priority=Priority.NORMAL,
                kind="burnout_partner",
                buttons=[
                    Button("That's fine", "burnout", {"do": "keep", **payload}),
                    Button("Give them back", "burnout", {"do": "give_back", **payload}),
                ],
                deadline=clock.now(),
            )

    def _still(self, member: Member) -> list[Task]:
        """Their one-off things still open."""
        return [
            t
            for t in self.board.open_for(member)
            if t.assignee == member.id and not t.shared and not t.repeats and not t.check_in
        ]

    def _ending(self, member: Member) -> tuple[str, list[Button]]:
        still, today = self._still(member), self.board.today()
        past = any(t.due_on is not None and t.due_on < today for t in still)
        fresh = FRESH if past else NOTHING_PILED
        if not still:
            return OFF_TEXT.format(fresh=fresh, open="."), []
        n = len(still)
        count = OPEN_ONE if n == 1 else OPEN_SOME.format(n=WORDS[n] if n < len(WORDS) else n)
        show = Button("Show me", "burnout", {"do": "show"})
        return OFF_TEXT.format(fresh=fresh, open=count), [show]

    # ----- the two weeks ------------------------------------------------------------------

    def current(self, member: Member) -> dict[str, Any] | None:
        row = self.db.one(
            "SELECT * FROM burnout_easing WHERE member_id = ? AND ended_at IS NULL "
            "ORDER BY id DESC",
            (member.id,),
        )
        if row is None or clock.now() >= datetime.fromisoformat(row["started_at"]) + LASTS:
            return None
        return row

    def going(self) -> set[int]:
        """The ids of everyone easing back now."""
        rows = self.db.query("SELECT member_id FROM burnout_easing WHERE ended_at IS NULL")
        members = (self.services.store.get_member(r["member_id"]) for r in rows)
        return {m.id for m in members if self.current(m) is not None}

    def first_week(self, member: Member) -> bool:
        row = self.current(member)
        return row is not None and self._week(row) == 0

    def _week(self, row: dict[str, Any]) -> int:
        return int(clock.now() - datetime.fromisoformat(row["started_at"]) >= FIRST_WEEK)

    def _slow(self, task: Task, member: Member) -> dict[str, Any] | None:
        """Their easing, when this is one of the things it brings back slowly."""
        if task.assignee != member.id or task.shared or task.either or task.check_in:
            return None
        row = self.current(member)
        if (
            row is None
            or self._usual(task, member)
            or (task.due_on is not None and self.board.time_of(task) is not None)
            or self.board.made_at(task) >= datetime.fromisoformat(row["started_at"])
        ):
            return None
        return row

    def eased(self, task: Task, member: Member) -> bool:
        """The board's `kept_back`: still to come, so it's not on what they're shown."""
        row = self._slow(task, member)
        return row is not None and not self.db.one(
            "SELECT 1 FROM burnout_eased WHERE easing_id = ? AND task_id = ?", (row["id"], task.id)
        )

    async def _quiet(
        self, task: Task, member: Member, not_before: datetime | None, deadline: datetime | None
    ) -> bool:
        """The board's `own_nudges`: these come from `bring`, a day's one or two."""
        return self._slow(task, member) is not None

    async def bring(self) -> int:
        """The job: the day's one or two, the lightest first; and the end of it."""
        brought, now = 0, clock.now()
        for row in self.db.query("SELECT * FROM burnout_easing WHERE ended_at IS NULL"):
            member = self.services.store.get_member(row["member_id"])
            if now >= datetime.fromisoformat(row["started_at"]) + LASTS:
                await self._over(member, row)
                continue
            await self.drop_dates(member)
            brought += await self._bring(member, row)
        return brought

    async def _bring(self, member: Member, row: dict[str, Any]) -> int:
        today, local = self.board.today(), clock.now().astimezone(self.board.tz())
        rows = self.db.query("SELECT * FROM burnout_eased WHERE easing_id = ?", (row["id"],))
        so_far = sum(1 for r in rows if r["day"] == today.isoformat())
        began = datetime.fromisoformat(row["started_at"]).astimezone(self.board.tz()).date()
        if (
            began == today  # the day it ended is left alone
            or so_far >= A_DAY[self._week(row)]
            or not SAY_AT[so_far] <= local.time() < SAY_UNTIL
        ):
            return 0
        last = {r["task_id"]: r["day"] for r in sorted(rows, key=lambda r: r["day"])}
        waiting = [
            t
            for t in self.board.open_for(member)
            if t.status == "open"
            and self._slow(t, member) is not None
            and (t.due_on is None or t.due_on <= today)
            and last.get(t.id) != today.isoformat()
            and not self.board.held(t, member)
            and not self.board.waiting_on(t)
        ]
        if not waiting:
            return 0
        rank = {"low": 0, "normal": 1, "high": 2}
        task = min(
            waiting,
            key=lambda t: (last.get(t.id, ""), t.effort, rank.get(t.importance, 1), t.id),
        )
        self.db.execute(
            "INSERT INTO burnout_eased (easing_id, task_id, day) VALUES (?, ?, ?)",
            (row["id"], task.id, today.isoformat()),
        )
        await self.services.outbox.send(
            member,
            EASE_TEXT.format(title=task.title),
            priority=Priority.NORMAL,
            kind=KIND,
            buttons=[
                Button("Done", "burnout", {"do": "done", "task": task.id}),
                Button("Not now", "burnout", {"do": "not_now", "task": task.id}),
            ],
            dedupe_key=f"burnout-ease-{row['id']}-{task.id}-{today.isoformat()}",
        )
        return 1

    def _still_open(self, member: Member, row: dict[str, Any]) -> str | None:
        """Held a while: only while it's still that easing's day, and still open."""
        task = self._open(json.loads(row["buttons"])[0]["payload"]["task"])
        return str(row["text"]) if task is not None and self.current(member) is not None else None

    async def _over(self, member: Member, row: dict[str, Any]) -> None:
        self.db.execute(
            "UPDATE burnout_easing SET ended_at = ? WHERE id = ?",
            (to_utc_iso(clock.now()), row["id"]),
        )
        for stay in self._stays(row["id"]):
            await self._give_back(stay, member)
        log.info("Member %s has eased back from burnout mode", member.id)

    def _stays(self, easing_id: int) -> list[dict[str, Any]]:
        return self.db.query("SELECT * FROM burnout_stays WHERE easing_id = ?", (easing_id,))

    async def _give_back(self, stay: dict[str, Any], member: Member) -> None:
        self.db.execute(
            "DELETE FROM burnout_stays WHERE easing_id = ? AND task_id = ?",
            (stay["easing_id"], stay["task_id"]),
        )
        task = self._open(stay["task_id"])
        if task is not None and task.assignee == stay["to_member"]:
            await self.board.reassign(task.id, member)

    async def everything_back(self, member: Member) -> str:
        """They'd like it all as usual, now."""
        row = self.current(member)
        if row is None:
            return NOT_EASING_TEXT
        waiting = [t for t in self.board.open_for(member) if self._slow(t, member) is not None]
        await self._over(member, row)
        for task in waiting:  # their nudges trickle out in good moments
            if task.due_on is None or task.due_on <= self.board.today():
                await self.board.prompt(
                    task,
                    priority=Priority.LOW,
                    not_before=clock.now() + AFTER_ASKING,
                    after_deadline=True,
                )
        return BACK_TEXT

    def back_in(self, member: Member) -> list[tuple[int, int]]:
        """Burnout mode is on again: the easing is over with nothing said. Returns what the
        partner still has, (task, who), to go on with."""
        row = self.db.one(
            "SELECT * FROM burnout_easing WHERE member_id = ? AND ended_at IS NULL", (member.id,)
        )
        if row is None:
            return []
        self.db.execute(
            "UPDATE burnout_easing SET ended_at = ? WHERE id = ?",
            (to_utc_iso(clock.now()), row["id"]),
        )
        kept = [(int(s["task_id"]), int(s["to_member"])) for s in self._stays(row["id"])]
        self.db.execute("DELETE FROM burnout_stays WHERE easing_id = ?", (row["id"],))
        found = ((self._open(task_id), to) for task_id, to in kept)
        return [(t.id, to) for t, to in found if t is not None and t.assignee == to]

    # ----- the buttons ----------------------------------------------------------------------

    async def on_tap(self, event: InboundEvent) -> bool:
        assert event.button is not None
        payload, member = event.button.payload, event.member
        action, message = payload.get("do"), event.button.message_id
        if action == "show":
            still = [f"• {t.title}" for t in self._still(member)]
            more = [f"• and {len(still) - MOST_LISTED} more"] if len(still) > MOST_LISTED else []
            text = SHOW_TEXT.format(things="\n".join([*still[:MOST_LISTED], *more]))
            await self.services.outbox.send(member, text, priority=Priority.REPLY)
            return True
        if action == "done":
            text = await self.board.complete(
                int(payload["task"]), member, interactive=True, tapped=message
            )
        elif action == "not_now":
            text = NOT_NOW_TEXT
        elif action == "keep":
            text = KEEP_TEXT
        elif action == "give_back":
            whose = self.db.scalar(
                "SELECT member_id FROM burnout_easing WHERE id = ?", (payload["easing"],)
            )
            if whose is None:
                return True
            owner = self.services.store.get_member(whose)
            for stay in self._stays(int(payload["easing"])):
                if stay["to_member"] == member.id:
                    await self._give_back(stay, owner)
            text = GAVE_BACK_TEXT.format(name=owner.name)
        else:
            return False
        if message is not None:
            await self.services.outbox.edit(member, message, text)
        return True
