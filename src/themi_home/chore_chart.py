"""Only so many chores on someone's chart at a time (C2d, Erin's ideas #16 and #17).

A long chore chart is overwhelming, so a person can choose how many of their chores
the wall shows at once (`chart_limit`; Erin's is 1). The rest wait in Themi, off the
wall, without nudges, until one comes up:

- High-importance chores (medicines, or anything set high) always show and don't count.
  A chore for either of you counts for the person with the limit, unless they chose
  otherwise (`chart_counts_shared`); while it waits for them it stays on the wall for the
  other person.
- Which one comes up: chores due today or earlier (or due whenever), the most overdue
  first, then the more important, then the oldest. Nothing comes up before it's due
  (#14), except when asked for.
- A chore that's up stays up until its round is done or moves, even across days. Done
  (ticked on the wall or in Themi, or deleted on the wall), the next sync brings up the
  next one.
- In chat, `change_chore_chart`: "a different one" puts the current chore back for the
  day and brings up another; "another one" adds one on top of the limit.

The chore sync (`themi_cozyla.cozyla_chores`) asks this module what each chore's wall
people are; holds keep waiting chores' nudges back (`TaskBoard.holds`).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

from pydantic import field_validator

from themi import clock
from themi.accounts import InvalidValue, Member, NotFound, PermissionDenied
from themi.accounts.preferences import Preferences
from themi.accounts.setting import setting
from themi.accounts.store import MAX_CHART_LIMIT
from themi.accounts.together import together
from themi.channels.kinds import MessageKind
from themi.core.services import Services
from themi.core.tools import ToolContext, ToolFailed, tool
from themi.core.wording import and_list
from themi.localtime import to_utc_iso
from themi.migration import ownership as own
from themi.modules import STAYS_HOME, Module, ModuleContext, Said, icons
from themi.modules.groups import TASKS
from themi.standard.repeat import fixed_days
from themi.standard.tasks import Task, TaskBoard, nudged_task
from themi_home import keys

log = logging.getLogger(__name__)

RANK = {"low": 0, "normal": 1, "high": 2}
REFRESH_EVERY = timedelta(minutes=5)  # as often as the wall's sync


def day_words(day: date) -> str:
    """ "Sunday 1 Nov": the day a chore shows on the chart, which is what people ask about."""
    return f"{day:%A} {day.day} {day:%b}"


def is_routine(task: Task) -> bool:
    """A check-in on fixed days: it lives on the wall as a routine (C3), not a chore."""
    return task.check_in and fixed_days(task.repeat)


@dataclass(frozen=True)
class Pick:
    member_id: int
    task_id: int
    due_on: str | None
    extra: bool
    prompted: bool


class ChartPreferences(Preferences):
    """CR7a: how many of each person's chores the wall shows at once (C2d), and whether
    chores for either of them count toward it. The cozyla_chores module's."""

    module: ClassVar[str] = "cozyla_chores"
    row: ClassVar[str] = "chart"
    row_title: ClassVar[str] = "My chore chart"
    chart_limit: int = setting(
        0,
        "Show",
        "0 shows them all. The rest wait their turn; medicines and other important chores "
        "always show.",
        unit="of my chores at a time",
        low=0,
        high=MAX_CHART_LIMIT,
    )
    chart_counts_shared: bool = setting(
        True,
        "Chores any of us can do count toward that number",
        "Unticked, chores that aren't one person's always show too.",
    )

    def said(self) -> str:
        if self.chart_limit == 0:
            return "All of my chores"
        return f"{self.chart_limit} of my chores at a time"

    @field_validator("chart_limit")
    @classmethod
    def _limit(cls, value: int) -> int:
        if not 0 <= value <= MAX_CHART_LIMIT:
            raise ValueError(f"chores at a time is between 0 and {MAX_CHART_LIMIT}")
        return value


class ChartQueue:
    def __init__(self, services: Services, board: TaskBoard) -> None:
        self.services = services
        self.board = board
        self.store = services.store
        self.db = services.store.db
        self._refreshed_at: datetime | None = None
        # A display that keeps the chart (the wall) refreshes it in its own sync, at its
        # moments; with none, the chart refreshes itself.
        self.display_refreshes = False

    def install(self) -> None:
        self.services.provide(keys.chart_queue, self)
        self.board.holds.append(self.held)
        self.services.tools.register(put_task_on_chore_chart)
        self.services.tools.register(set_chore_chart_limit)
        self.services.tools.register(change_chore_chart)

    # ----- what's on the chart (CR21a: its own table, in place of tasks.on_chart) ---------

    def has(self, task_id: int) -> bool:
        """A one-off someone put on the chart."""
        return bool(self.db.scalar("SELECT 1 FROM chart_tasks WHERE task_id = ?", (task_id,)))

    def on_chart(self, task: Task) -> bool:
        """A chore, or a one-off someone put on the chart."""
        return task.repeats or self.has(task.id)

    async def put_on(self, task_id: int, by: Member, on: bool = True) -> Task:
        """Put a one-off task on the chore chart (or take it off, back to the to-do list).
        Repeating chores are always on the chart."""
        task = self.board.get(task_id)
        if not self.board.can_edit(task, by):
            raise PermissionDenied("only the person doing it, whoever added it, or an admin")
        self.take_off(task_id)
        if on:
            self.db.execute(
                "INSERT INTO chart_tasks (task_id, added_at) VALUES (?, ?)",
                (task_id, to_utc_iso(clock.now())),
            )
        self._refreshed_at = None  # what's up may change now
        task = self.board.get(task_id)
        await self.board.changed(task, "moved", True)
        return task

    def take_off(self, task_id: int) -> None:
        self.db.execute("DELETE FROM chart_tasks WHERE task_id = ?", (task_id,))

    # ----- what counts, and what's up ------------------------------------------------------

    def prefs(self, member: Member) -> ChartPreferences:
        return self.store.preferences(member.id, ChartPreferences)  # CR7a

    def counts(self, task: Task, member: Member) -> bool:
        """One of this person's chores that their limit applies to."""
        if task.either or task.shared:
            # whether shared ones count
            theirs = task.is_for(member.id) and self.prefs(member).chart_counts_shared
        else:
            theirs = task.assignee == member.id
        return (
            theirs
            and task.status in ("open", "snoozed")
            and self.on_chart(task)
            and not is_routine(task)
            and task.importance != "high"
        )

    def picks(self, member: Member) -> list[Pick]:
        """The chores up on this person's chart, still for the round they were picked for."""
        found = []
        for row in self.db.query(
            "SELECT * FROM cozyla_chart_picks WHERE member_id = ? ORDER BY picked_at, task_id",
            (member.id,),
        ):
            pick = Pick(
                row["member_id"],
                row["task_id"],
                row["due_on"],
                bool(row["extra"]),
                bool(row["prompted"]),
            )
            if self._still_up(pick, member):
                found.append(pick)
        return found

    def _still_up(self, pick: Pick, member: Member) -> bool:
        try:
            task = self.board.get(pick.task_id)
        except NotFound:
            return False
        return self.counts(task, member) and pick.due_on == _iso(task.due_on)

    def is_up(self, task: Task, member: Member) -> bool:
        return any(p.task_id == task.id for p in self.picks(member))

    def up_for(self, member: Member) -> list[Task]:
        """CR21a: their chores up now: the picks when they have a limit, else their chart's
        chores due today or before."""
        if self.prefs(member).chart_limit > 0:
            self._keep_fresh()
            return [self.board.get(p.task_id) for p in self.picks(member)]
        today = self.today()
        return [
            t
            for t in self.board.open_for(member)
            if self.on_chart(t) and not is_routine(t) and (t.due_on or today) <= today
        ]

    def chart_for(self, member: Member, today: date) -> list[Task]:
        """Their chores up on the chart now, as the wall shows them (C2d: up to their limit,
        plus the important ones that always show), oldest first. The chore chart picture's
        column, and F43b's "On the chart"."""
        up = list(self.up_for(member))
        seen = {t.id for t in up}
        for task in self.board.open_for(member):  # the important ones always show (C2d)
            if (
                task.id not in seen
                and task.importance == "high"
                and self.on_chart(task)
                and not is_routine(task)
                and (task.due_on or today) <= today
            ):
                up.append(task)
        return sorted(up, key=lambda t: (t.due_on or today, t.title))

    def held(self, task: Task, member: Member) -> bool:
        """Waiting its turn: this person has a limit, it counts, and it isn't up."""
        limit = self.prefs(member).chart_limit
        if limit > 0:
            self._keep_fresh()
        return limit > 0 and self.counts(task, member) and not self.is_up(task, member)

    def _keep_fresh(self) -> None:
        """CR21a: chores come up with no wall too. A display's sync refreshes the chart
        every few minutes; without one, it's refreshed here, as often."""
        if self.display_refreshes:
            return
        now = clock.now()
        if self._refreshed_at is None or now - self._refreshed_at >= REFRESH_EVERY:
            self.refresh()

    def limited(self) -> list[Member]:
        return [m for m in self.store.list_members() if self.prefs(m).chart_limit > 0]

    # ----- bringing chores up -------------------------------------------------------------

    def refresh(self) -> list[tuple[Member, Task]]:
        """Drop picks whose round is over, fill each limited chart up to its limit, and keep
        waiting chores' nudges back. Returns the chores up that haven't had their nudge."""
        self._refreshed_at = clock.now()
        unprompted = []
        today = self.today()
        for member in self.limited():
            self._forget_finished(member)
            up = self.picks(member)
            for _ in range(self.prefs(member).chart_limit - sum(not p.extra for p in up)):
                task = self._next(member, today)
                if task is None:
                    break
                self._pick(member, task)
            for pick in self.picks(member):
                if not pick.prompted:
                    unprompted.append((member, self.board.get(pick.task_id)))
            self._quiet_waiting(member)
        return unprompted

    def prompted(self, member: Member, task: Task) -> None:
        self.db.execute(
            "UPDATE cozyla_chart_picks SET prompted = 1 WHERE member_id = ? AND task_id = ?",
            (member.id, task.id),
        )

    def done_on_wall(self, task: Task) -> Member | None:
        """Who had this chore up, so a delete on the wall completes it as them."""
        for member in self.limited():
            if self.is_up(task, member):
                return member
        return None

    def _next(self, member: Member, today: date, *, ahead: bool = False) -> Task | None:
        """The next chore to come up: due ones first; `ahead` lets one not yet due come up
        when nothing else is waiting (asked for in chat)."""
        waiting = self.waiting(member, today)
        due = [t for t in waiting if (t.due_on or today) <= today]
        if due:
            return min(due, key=lambda t: _due_key(t, today))
        if not ahead or not waiting:
            return None
        return min(waiting, key=lambda t: (t.due_on or today, -RANK[t.importance], t.id))

    def waiting(self, member: Member, today: date) -> list[Task]:
        """This person's chores that could come up: open, not up, not passed over today, and
        not waiting for another chore to be done first (T2)."""
        up = {p.task_id for p in self.picks(member)}
        skipped = {
            r["task_id"]
            for r in self.db.query(
                "SELECT task_id FROM cozyla_chart_skips WHERE member_id = ? AND day = ?",
                (member.id, today.isoformat()),
            )
        }
        return [
            t
            for t in self.board.open_for(member) + self._either_for(member)
            if t.status == "open"
            and self.counts(t, member)
            and t.id not in up | skipped
            and not self.board.waiting_on(t)
        ]

    def _either_for(self, member: Member) -> list[Task]:
        """Chores this person shares whose turn-keeper is someone else."""
        rows = self.db.query(
            "SELECT id FROM tasks WHERE either = 1 AND shared = 0 AND assignee IS NOT ? "
            "AND status IN ('open', 'snoozed')",
            (member.id,),
        )
        found = [self.board.get(r["id"]) for r in rows]
        return [t for t in found if t.is_for(member.id)]

    def _pick(self, member: Member, task: Task, *, extra: bool = False, prompted: bool = False):
        self.db.execute(
            "INSERT INTO cozyla_chart_picks (member_id, task_id, due_on, extra, prompted, "
            "picked_at) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(member_id, task_id) DO UPDATE SET "
            "due_on = excluded.due_on, extra = excluded.extra, prompted = excluded.prompted, "
            "picked_at = excluded.picked_at",
            (
                member.id,
                task.id,
                _iso(task.due_on),
                int(extra),
                int(prompted),
                to_utc_iso(clock.now()),
            ),
        )
        log.info("Chore %s is up on member %s's chart", task.id, member.id)

    def _drop(self, member: Member, task_id: int) -> None:
        self.db.execute(
            "DELETE FROM cozyla_chart_picks WHERE member_id = ? AND task_id = ?",
            (member.id, task_id),
        )

    def _forget_finished(self, member: Member) -> None:
        up = {p.task_id for p in self.picks(member)}
        for row in self.db.query(
            "SELECT task_id FROM cozyla_chart_picks WHERE member_id = ?", (member.id,)
        ):
            if row["task_id"] not in up:
                self._drop(member, row["task_id"])

    def _quiet_waiting(self, member: Member) -> None:
        """Take back nudges to this person queued for chores now waiting their turn."""
        for row in self.services.outbox.waiting("task-", member):
            task_id = nudged_task(row)
            if task_id is not None and self.held(self.board.get(task_id), member):
                self.services.outbox.cancel(row["id"])

    # ----- asked for in chat --------------------------------------------------------------

    def change(self, member: Member, action: str, task_id: int) -> str:
        if self.prefs(member).chart_limit == 0:
            raise ToolFailed(
                "They have no limit on the chart, so all their chores show already. "
                "set_chore_chart_limit sets one."
            )
        today = self.today()
        wanted = self._wanted(member, task_id) if task_id else None
        up = self.picks(member)
        if wanted is not None and any(p.task_id == wanted.id for p in up):
            return f"{wanted.title} is already up on their chart."
        if action == "another":
            task = wanted or self._next(member, today, ahead=True)
            if task is None:
                return "Nothing else is waiting: every chore of theirs is up or done."
            self._pick(member, task, extra=True, prompted=True)
            return self._up_words(task, today, "also up")
        current = next((p for p in up if not p.extra), up[0] if up else None)
        if current is not None:  # passed over for today, so it isn't picked straight back
            self.db.execute(
                "INSERT OR IGNORE INTO cozyla_chart_skips (member_id, task_id, day) "
                "VALUES (?, ?, ?)",
                (member.id, current.task_id, today.isoformat()),
            )
        task = wanted or self._next(member, today, ahead=True)
        if task is None:
            if current is not None:
                self.db.execute(
                    "DELETE FROM cozyla_chart_skips WHERE member_id = ? AND task_id = ? AND "
                    "day = ?",
                    (member.id, current.task_id, today.isoformat()),
                )
            return "That's the only chore waiting, so it stays up."
        words = self._up_words(task, today, "up now")
        if current is not None:
            self._drop(member, current.task_id)
            words += f" {self.board.get(current.task_id).title} waits until tomorrow."
        self._pick(member, task, extra=current.extra if current else False, prompted=True)
        return words

    def _wanted(self, member: Member, task_id: int) -> Task:
        try:
            task = self.board.get(task_id)
        except NotFound as exc:
            raise ToolFailed("There's no task with that number.") from exc
        if not self.counts(task, member):
            if task.importance == "high" and self.on_chart(task):
                raise ToolFailed(f"{task.title} always shows on their chart (it's important).")
            raise ToolFailed(f"{task.title} isn't one of their chores for the chart.")
        return task

    @staticmethod
    def _up_words(task: Task, today: date, how: str) -> str:
        due = task.due_on or today
        when = "" if due <= today else f" (not due until {due:%A}; done now, it counts)"
        return (
            f"{task.title} is {how} on their chore chart{when}; the wall has it within a few "
            "minutes."
        )

    def today(self) -> date:
        family = self.store.get_family()
        return clock.now().astimezone(ZoneInfo(family.timezone if family else "UTC")).date()


def _iso(day: date | None) -> str | None:
    return day.isoformat() if day else None


def _due_key(task: Task, today: date) -> tuple[Any, ...]:
    due = task.due_on or today
    return (due >= today, due, -RANK[task.importance], task.id)


def _queue(ctx: ToolContext) -> ChartQueue:
    queue = ctx.services.maybe(keys.chart_queue)
    if queue is None:
        raise ToolFailed("The wall's chore chart isn't connected.")
    return queue


@tool(
    "set_chore_chart_limit",
    "How many of this person's chores the wall's chore chart shows at a time ('just one chore "
    "at a time'); the rest wait their turn in Themi, without nudges. limit: 0 shows them all, "
    "-1 keeps it as it is. shared_count: whether shared chores (anyone's to do) count toward it "
    "('yes'), always show ('no'), or 'keep'. High-importance chores (medicines) always show "
    "and don't count. This is a setting, never a rule.",
    {
        "limit": {"type": "integer"},
        "shared_count": {"type": "string", "enum": ["yes", "no", "keep"]},
    },
)
async def set_chore_chart_limit(ctx: ToolContext, args: dict[str, Any]) -> str:
    shared = {"yes": True, "no": False}.get(args["shared_count"])
    try:
        prefs = ctx.services.store.save_preferences(
            ctx.member,
            ctx.member.id,
            ChartPreferences,
            chart_limit=args["limit"] if args["limit"] >= 0 else None,
            chart_counts_shared=shared,
        )
    except InvalidValue as exc:
        raise ToolFailed(str(exc)) from exc
    if prefs.chart_limit == 0:
        return "All their chores show on the wall's chart, within a few minutes."
    anyone = together(ctx.services.store).any_of_you
    shared_words = (
        f"chores for {anyone} count toward it"
        if prefs.chart_counts_shared
        else f"chores for {anyone} always show"
    )
    return (
        f"Their chart shows {prefs.chart_limit} chore(s) at a time from the next sync (a few "
        f"minutes); important ones always show, and {shared_words}. Ticking or deleting one "
        "there brings up the next."
    )


@tool(
    "change_chore_chart",
    "For someone who sees a few chores at a time on the wall's chart: 'a different one' "
    "(action different: the current one waits until tomorrow, another comes up) or 'another "
    "one' (action another: one more on top of their limit). task_id: the chore they asked "
    "for, or 0 for Themi's pick (the most overdue, then the most important).",
    {
        "action": {"type": "string", "enum": ["different", "another"]},
        "task_id": {"type": "integer"},
    },
)
async def change_chore_chart(ctx: ToolContext, args: dict[str, Any]) -> str:
    member = ctx.services.store.get_member(ctx.member.id)
    return _queue(ctx).change(member, args["action"], args["task_id"])


@tool(
    "put_task_on_chore_chart",
    "Put a one-off task on the Cozyla wall's chore chart instead of its to-do list ('move it "
    "to chores', 'my chores' is the chart). Repeating chores are on the chart already; the "
    "chart isn't one of the to-do lists. To take it back to the to-do list, use "
    "put_task_on_wall_list. routine_item: an item on one of their routines to move to the "
    "chart instead ('move the vacuum water item to my chore chart'), with task_id 0; it "
    "comes off the routine and becomes a chore, in one call. Otherwise ''.",
    {"task_id": {"type": "integer"}, "routine_item": {"type": "string"}},
)
async def put_task_on_chore_chart(ctx: ToolContext, args: dict[str, Any]) -> str:
    board, chart = ctx.services.get(keys.taskboard), ctx.services.get(keys.chart_queue)
    item = " ".join(str(args.get("routine_item") or "").split())
    if item and not int(args.get("task_id") or 0):
        return await _routine_item_to_chart(ctx, item)
    try:
        task = await chart.put_on(args["task_id"], ctx.member)
    except NotFound as exc:
        raise ToolFailed("There's no task with that number.") from exc
    except PermissionDenied as exc:
        raise ToolFailed("That task isn't theirs to change.") from exc
    day = day_words(task.due_on or board.today())
    return (
        f"Task {task.id} ({task.title}) is moving to the wall's chore chart, where it shows on "
        f"{day} (its day). It's off the to-do list, and the chart has it within a few minutes. "
        f"Tell them the day it shows."
    )


async def _routine_item_to_chart(ctx: ToolContext, title: str) -> str:
    """F32b (bug #171): a routine item becomes a chore on the chart, in one call. Just for
    one day, it's a one-off due that day; otherwise a repeating chore on the item's days."""
    from themi.standard.repeat import parse
    from themi.standard.routines import DAY_NAMES, item_for

    routines = ctx.services.maybe(keys.routines)
    if routines is None:
        raise ToolFailed("Routines aren't set up, so there's no routine item to move.")
    board, chart = ctx.services.get(keys.taskboard), ctx.services.get(keys.chart_queue)
    item, _ = item_for(ctx, title)
    routine, owner = routines.get(item.routine_id), routines.owner(item)
    name = routine.name.lower()
    where = (
        f"from your {name} routine"
        if owner.id == ctx.member.id
        else (f"from {owner.name}'s {name} routine")
    )
    whose = "your" if owner.id == ctx.member.id else f"{owner.name}'s"
    routines.remove_item(item)  # the wall's routine follows at its next sync
    task = await board.create(
        ctx.member, item.title, "physical", 1, item.only_on, interactive=True, assignee=owner
    )
    if item.only_on is not None:
        await chart.put_on(task.id, ctx.member)
        day = "today" if item.only_on == board.today() else day_words(item.only_on)
        return f"Moved {item.title} {where} to the chore chart, for {day}. Say it in a line."
    days = and_list([DAY_NAMES[d] for d in item.days])
    phrase = f"every {days}" if item.days else "every day"
    await board.set_schedule(task.id, ctx.member, repeat=parse(phrase, board.today()))
    when = (
        "every day" if not item.days else "on " + and_list([DAY_NAMES[d] + "s" for d in item.days])
    )
    return (
        f"{item.title} is a chore now, {when}, on {whose} column of the chart. It's off the "
        f"{name} routine. Say it in a line."
    )


class ChoreChartModule(Module):
    """C2b-C2d, CR21a: the chore chart, with or without a display: how many of each
    person's chores are up at once, which come up, "a different one". A display (the
    Cozyla wall) shows it; the dashboard does too."""

    name = "chore_chart"
    message_kinds = (MessageKind("chart", "capacity"),)
    title = "Chore chart"
    group = TASKS
    icon = icons.WEEK
    summary = "The family's chore chart: who does what, and how many each day."
    outside = STAYS_HOME
    sample = (
        Said("just one chore at a time on my chart", me=True),
        Said(
            "Your chart shows one chore at a time from now on. The rest wait their "
            "turn, with no nudges."
        ),
    )
    preferences = ChartPreferences  # stored under "cozyla_chores", where they always were
    requires = ("tasks",)
    migrations = Path(__file__).parent / "chore_chart_schema"
    ownership = own.tables(  # MG1
        {
            "chart_tasks": own.HOUSEHOLD,
        }
    )

    def install(self, ctx: ModuleContext) -> None:
        queue = ChartQueue(ctx.services, ctx.get(TaskBoard))
        queue.install()
        from themi_home.chore_card import show_chore_chart

        ctx.tool(show_chore_chart)  # DC9: the chart as a picture
        ctx.dashboard_panel(
            "dashboard/chore_chart.html", 25, values=lambda member: {"chart": queue.up_for(member)}
        )
