"""The wall's routines, and Themi's check-ins on them (C3).

Routines are one person's repeating "did you...?" for a part of the day
(Morning, Afternoon, Evening): walk the dog, cycle the dishwasher, take meds.
The family decided (2026-10-26) that Themi should say when a whole part of
the day's routine isn't done. Each sync (the `cozyla.routines` job):

- Morning and evening checks: after the morning (from noon) and in the
  evening (from an hour before quiet hours), if any of a person's routines
  for that part of the day are still open, one message lists them, with a
  button per routine that ticks it on the wall. All done: nothing is sent.
  Each check also feeds the energy model (as device activity, which the
  person can switch off): a part of the day done is a small lift, one left
  undone a small dip. That's Erin's idea #4 ("are we falling behind?")
  without a dishwasher sensor; people see words, never scores.
- Themi's check-ins (F8: a repeating task made with check_in, on fixed
  days) are that person's routine on the wall, for the part of the day of
  their time, kept by Themi like the chore chart (C2b): put back if changed
  there, made again if deleted. A tick on the wall closes the round; a round
  done in Themi ticks the wall. They're left out of the checks, since Themi
  nudges for them itself.

Wall routines that aren't Themi's stay the wall's: Themi reads them, ticks
them from a button, and never changes them.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from themi import clock
from themi.accounts import Member, NotFound
from themi.autonomy import ExecutionContext
from themi.channels.events import Button, InboundEvent
from themi.channels.outbox import Priority
from themi.core.services import Services
from themi.core.tools import (
    Proposal,
    ToolContext,
    ToolDeclined,
    ToolFailed,
    staged_tool,
    tool,
)
from themi.core.wording import words_in_common
from themi.localtime import member_day, to_utc_iso
from themi.standard.lists import name_key
from themi.standard.repeat import RepeatError, parse, read_back, round_end
from themi.standard.routines import (  # CR10a: the routines' own; the wall's built on them
    ALL_DONE_TEXT,
    CHECK_TEXT,
    EVENING_BEFORE_QUIET,
    ROUTINE_SIGNAL,
    SKIPPED_TEXT,
    already_there,
    asked_to_remove,
    clock_text,
)
from themi.standard.tasks import Task, TaskBoard
from themi_cozyla import keys
from themi_cozyla.connector import (
    WALL_WHERE,
    CozylaClient,
    CozylaError,
    Routine,
    RoutineRecord,
)
from themi_cozyla.connector.client import refused
from themi_cozyla.connector.emoji import better_icon, routine_icon
from themi_cozyla.connector.schedule import to_wall, wall_can_say, with_round_days
from themi_cozyla.cozyla_chores import LOOK_BACK, is_routine
from themi_cozyla.cozyla_todos import backoff, member_map
from themi_google.events import title_matches
from themi_home.groceries import and_list

if TYPE_CHECKING:
    from themi.standard.routines import Item
    from themi.standard.routines import Routine as ThemiRoutine
    from themi_cozyla.routines_wall import RoutinesWall

log = logging.getLogger(__name__)

MOVED_FOR = timedelta(hours=1)  # F103e: how long a moved task's place says where it went
FRAME_DOWN_TEXT = " The Cozyla frame isn't answering, so it goes on there once it does."

MORNING_CHECK = time(12)
MORNING_CHECK_ENDS = time(17)  # the wall's evening: a morning check after it is no use (#96)
CHECKED_PARTS = ("Morning", "Evening")
ONCE = "today"  # add_to_wall_routine's repeat for just today
ROUTINE_GONE = 30005  # the wall's answer to deleting a routine it no longer has (bug #141)
JUST_TODAY = re.compile(r"\b(?:today|tonight|just for|this (?:morning|afternoon|evening))\b")
EVERY_DAY = re.compile(  # bug #47: these keep an item, whatever the model sent
    r"\b(?:until further notice|from now on|every (?:day|morning|afternoon|evening|night)|"
    r"always|for good|permanently)\b"
)
# Bug #133: "move it to my evening routine" for a task someone has made a new item beside it.
MOVED = re.compile(
    r"\b(?:move|moving|take (?:it |that )?over|taking (?:it )?over|instead of|task)\b"
)
PARTS = ("Morning", "Afternoon", "Evening")
ADD_CATEGORY, ADD_EXECUTOR = "wall_routine_add", "cozyla.add_routine"


def part_of_day(at: time | None) -> str:
    """The wall's part of the day for a time: no time counts as the morning."""
    if at is None or at < time(12):
        return "Morning"
    return "Afternoon" if at < time(17) else "Evening"


@dataclass(frozen=True)
class MovedTask:
    """F103e: a task that's now a step of a routine the wall shows later."""

    task: Task
    item_id: int
    member: Member  # whose routine
    part: str  # "Evening"
    today: bool  # it's on today's
    at: datetime


class CozylaRoutines:
    def __init__(self, services: Services, board: TaskBoard, client: CozylaClient) -> None:
        self.services = services
        self.board = board
        self.client = client
        self.store = services.store
        self.db = services.store.db
        self._read_failures = 0
        self._read_after: datetime | None = None
        self._to_member: dict[str, int] = {}
        self._to_cozyla: dict[int, str] = {}
        # R1b: Themi checks the routines (they're Themi's, shown on the wall), so the wall's
        # own checks stop.
        self.checks_by_themi = False
        self.mirror: RoutinesWall | None = None  # it sets this itself, once installed
        # F103e: tasks moved to a later routine. A line for an hour, so it isn't kept.
        self._moves: dict[int, MovedTask] = {}

    def install(self) -> None:
        self.services.button_handlers["routine"] = self.on_button
        self.services.autonomy.executors.register(ADD_EXECUTOR)(self._execute_add)
        self.services.tools.register(add_to_wall_routine)
        self.services.tools.register(show_routine)
        self.services.provide(keys.wall_routines, self)

    async def sync(self) -> int:
        """Scheduler job: ticks both ways, Themi's check-ins on the wall, then the morning
        and evening checks. Returns how many checks were sent."""
        if self._read_after is not None and clock.now() < self._read_after:
            return 0
        today = self.today()
        try:
            routines = await self.client.routines()
            members = await self.client.members()
            records = await self.client.routine_records(today)
        except CozylaError as exc:
            log.warning("Cozyla routine sync waits: %s", exc)
            self._read_failures += 1
            self._read_after = clock.now() + backoff(self._read_failures)
            return 0
        self._read_failures, self._read_after = 0, None
        self._to_member = member_map(members, self.store.list_members())
        self._to_cozyla = {mid: uid for uid, mid in self._to_member.items()}
        try:
            await self._expire_once(today, {r.id for r in routines})
            await self._ticks_from_wall(today, records)
            await self._ticks_to_wall()
            await self._rest_of_round(today)
            await self._push({r.id: r for r in routines}, today)
            return await self._checks(today, records)
        except CozylaError as exc:
            log.warning("Cozyla routine sync stopped partway; next time it carries on: %s", exc)
            return 0

    # ----- items added to a routine (bug #22) ----------------------------------------------

    async def _execute_add(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        today = self.today()
        phrase = str(payload.get("repeat") or "")
        once = phrase == ONCE or not phrase  # payloads from before F14b: '' was just today
        if "once" in payload:
            once = bool(payload["once"])
        repeat = parse("every day" if once or not phrase else phrase, today)
        title, part = str(payload["title"])[:50], str(payload["part"])
        position = str(payload.get("position") or "end")
        schedule = to_wall(repeat, today)
        where, down, order, made = "", "", None, None
        try:
            member = await self._wall_member(ctx.member)
            if member is None:
                return "They aren't a member on the wall, so there's no routine to add it to."
            order, where = await self._order(member, part, position)
            made = await self.client.create_routine(member, title, part, schedule, order)
        except CozylaError as exc:
            if self.mirror is None:
                raise
            log.warning("A routine item waits for the wall: %s", exc)
            where, down = "", FRAME_DOWN_TEXT  # F103e: Themi has it, and the next sync sends it
        # F103e (bug #361): on Themi's routine before the task is closed, so it's never in
        # neither. The mirror finds the link and adds nothing.
        item = routine = None
        if self.mirror is not None:
            item, routine = self.mirror.made(
                ctx.member, title, part, schedule, only_on=today if once else None, wall_id=made
            )
        if made is not None:
            if once:
                self.just_for(made, ctx.member.id, today)
            if order is not None:
                where = await self._placed(made, title, part, schedule, today, order, where)
        later = self._later(item, routine)
        moved = await self._moved(payload, ctx, item, part, later)
        when = "just for today" if once else read_back(repeat)
        if later and routine is not None and item is not None and item.applies(today):
            return (
                f"{title} is on your {part.lower()} routine{where}, {when}, and the wall shows "
                f"it from {clock_text(routine.starts)}.{down}{moved}"
            )
        return (
            f"Added {title} to the {part.lower()} routine on the wall{where}"
            f"{', ' if once else ': '}{when}.{down}{moved}"
        )

    async def _wall_member(self, member: Member) -> str | None:
        """Their id on the wall."""
        known = self._to_cozyla.get(member.id)
        if known is not None:
            return known
        mapped = member_map(await self.client.members(), self.store.list_members())
        return next((uid for uid, mid in mapped.items() if mid == member.id), None)

    def _later(self, item: Item | None, routine: ThemiRoutine | None) -> bool:
        """Whether the wall doesn't show this item yet: its routine starts later today, or it
        isn't for today."""
        if item is None or routine is None:
            return False
        family = self.store.get_family()
        now = clock.now().astimezone(ZoneInfo(family.timezone if family else "UTC"))
        return routine.starts > now.time() or not item.applies(self.today())

    def moved_lately(self) -> list[MovedTask]:
        """F103e: tasks moved to a later routine in the last hour, while the step's still
        there and the wall doesn't show it, for the line in the task's place."""
        out = []
        for task_id, moved in list(self._moves.items()):
            item = self.mirror.routines.item(moved.item_id) if self.mirror else None
            if item is None or self.mirror is None or clock.now() - moved.at >= MOVED_FOR:
                del self._moves[task_id]
            elif self._later(item, self.mirror.routines.get(item.routine_id)):
                out.append(moved)
        return out

    async def move_back(self, task_id: int) -> str:
        """The line's Undo: the task is open again, and the step off the routine."""
        moved = self._moves.pop(task_id, None)
        if moved is None or self.mirror is None:
            return "That can't be undone now."
        item = self.mirror.routines.item(moved.item_id)
        task = await self.board.restore(task_id)
        if item is not None:
            self.mirror.routines.remove_item(item)
        return f"{task.title} is back."

    def just_for(self, routine_id: int, member_id: int, day: date) -> None:
        """A routine of the wall's for one day: it's deleted there the day after."""
        self.db.execute(
            "INSERT OR REPLACE INTO wall_routine_once (routine_id, member_id, day) "
            "VALUES (?, ?, ?)",
            (routine_id, member_id, day.isoformat()),
        )

    async def _moved(
        self, payload: dict[str, Any], ctx: ExecutionContext, item: Item | None, part: str,
        later: bool,
    ) -> str:  # fmt: skip
        """The task the item takes the place of is closed: it's only the routine item now,
        ticked on the wall like any other (bug #133)."""
        task_id = int(payload.get("task_id") or 0)
        if not task_id:
            return ""
        task = self.board.get(task_id)
        if task.status not in ("open", "snoozed"):
            return ""
        whose = self.board.whose_list(task)
        await self.board.cancel(task_id, ctx.member)
        if later and item is not None:
            self._moves[task_id] = MovedTask(
                task, item.id, ctx.member, part, item.applies(self.today()), clock.now()
            )
        return f" The task is closed and off {whose}: it's this item now."

    async def _order(self, member: str, part: str, position: str) -> tuple[float | None, str]:
        """The displayOrder that puts it there (bug #38), and the words for where; None for
        the end, where the wall puts new ones itself."""
        if position == "end":
            return None, ""
        mine = sorted(
            (r for r in await self.client.routines() if (r.member, r.part) == (member, part)),
            key=_display_order,
        )
        if not mine:
            return None, ""
        if position == "start":
            return _display_order(mine[0]) - 1, ", first"
        words = position.removeprefix("after:").strip()
        index = next((i for i, r in enumerate(mine) if title_matches(words, r.title)), None)
        if index is None:
            return None, f" (no item like '{words}' there, so it went at the end)"
        here = _display_order(mine[index])
        after = _display_order(mine[index + 1]) if index + 1 < len(mine) else here + 2
        return (here + after) / 2, f", after {mine[index].title}"

    async def _placed(
        self, routine_id: int, title: str, part: str, schedule: Any, today: date,
        order: float, where: str,
    ) -> str:  # fmt: skip
        """Read it back: the wall may keep its own order. Then once more by an update, and
        if that doesn't take either, say so rather than claim it."""
        for attempt in (1, 2):
            made = next((r for r in await self.client.routines() if r.id == routine_id), None)
            if made is None or _display_order(made) == order:
                return where
            if attempt == 1:
                await self.client.update_routine(made, title, part, schedule, today, order)
        return " (it went at the end: the wall kept its own order, so it needs moving there)"

    async def _expire_once(self, today: date, on_wall: set[int]) -> None:
        """Just-for-today items go the day after. One already gone from the wall is just
        forgotten: deleting it gets a refusal (bug #141). One the wall won't delete yet waits
        for the next sync, without holding up the rest."""
        for row in self.db.query(
            "SELECT routine_id FROM wall_routine_once WHERE day < ?", (today.isoformat(),)
        ):
            routine_id = row["routine_id"]
            if routine_id in on_wall:
                try:
                    await self.client.delete_routine(routine_id, today)
                except CozylaError as exc:
                    if exc.code != ROUTINE_GONE:
                        log.warning("A just-for-today routine item waits to go: %s", exc)
                        continue
            self.db.execute("DELETE FROM wall_routine_once WHERE routine_id = ?", (routine_id,))

    # ----- Themi's check-ins as routines ------------------------------------------------------

    async def _ticks_from_wall(self, today: date, records: list[RoutineRecord]) -> None:
        by_day: dict[date, list[RoutineRecord]] = {today: records}
        for link in self.db.query(
            "SELECT r.* FROM cozyla_routines r JOIN tasks t ON t.id = r.task_id "
            "WHERE t.status IN ('open', 'snoozed')"
        ):
            task = self.board.get(link["task_id"])
            days = [d for d in self.board.round_days(task) if today - LOOK_BACK <= d <= today]
            for day in days:  # an either-day round's tick can be on either day (F9a)
                if day not in by_day:
                    by_day[day] = await self.client.routine_records(day)
            records = [r for day in days for r in by_day[day]]
            for record in records:
                if record.routine_id != link["routine_id"] or not record.completed:
                    continue
                if not self._first_time(f"{record.routine_id}_{record.day}"):
                    continue
                doer = self.store.get_member(task.assignee) if task.assignee else self._admin()
                await self.board.complete(
                    task.id,
                    doer,
                    ticked_on=WALL_WHERE if task.assignee and not task.shared else None,
                )
                self._caught_up(task.id)
                break

    async def _ticks_to_wall(self) -> None:
        for link in self.db.query("SELECT * FROM cozyla_routines"):
            for run in self.db.query(
                "SELECT * FROM task_runs WHERE task_id = ? AND id > ? ORDER BY id",
                (link["task_id"], link["last_run"]),
            ):
                if not run["missed"] and run["due_on"]:
                    day = self.board.done_day(
                        date.fromisoformat(run["due_on"]),
                        datetime.fromisoformat(run["done_at"]),
                        self.board.get(link["task_id"]),
                        self.store.get_member(run["done_by"]) if run["done_by"] else None,
                    )
                    if day > self.today():
                        break  # F114b: done early; the wall won't tick a day to come: on its day
                    if await self._check(link["routine_id"], day):
                        self._first_time(f"{link['routine_id']}_{day}")
                self.db.execute(
                    "UPDATE cozyla_routines SET last_run = ? WHERE task_id = ?",
                    (run["id"], link["task_id"]),
                )

    async def _rest_of_round(self, today: date) -> None:
        """F9a's gap (F34cb): an either-day round done on Saturday leaves Sunday on the wall
        too. Sunday is ticked on Sunday (a day at a time, so the wall is never asked to tick
        a day still to come), and that tick isn't read back as another run."""
        for link in self.db.query("SELECT * FROM cozyla_routines"):
            task = self.board.get(link["task_id"])
            run = self.db.one(
                "SELECT * FROM task_runs WHERE task_id = ? AND missed = 0 AND due_on IS NOT NULL "
                "ORDER BY id DESC LIMIT 1",
                (task.id,),
            )
            if run is None or task.repeat is None:
                continue
            due_on = date.fromisoformat(run["due_on"])
            done = self.board.done_day(due_on, datetime.fromisoformat(run["done_at"]), task)
            end = round_end(task.repeat, due_on)
            if done < today <= end and not self._seen(f"{link['routine_id']}_{today}"):
                await self._check(link["routine_id"], today)
                self._first_time(f"{link['routine_id']}_{today}")

    async def _check(self, routine_id: int, day: date) -> bool:
        """Tick a day on the wall. One the wall refuses is let go, so it can't stop every sync
        after it (F114b); one that didn't get through is tried again."""
        try:
            await self.client.check_routine(routine_id, day, True)
        except CozylaError as exc:
            if not refused(exc):
                raise
            log.warning("Cozyla wouldn't tick routine %s on %s; let go: %s", routine_id, day, exc)
            return False
        return True

    async def _push(self, routines: dict[int, Routine], today: date) -> None:
        rows = self.db.query(
            "SELECT t.id FROM tasks t LEFT JOIN cozyla_routines r ON r.task_id = t.id "
            "WHERE r.task_id IS NOT NULL OR (t.status IN ('open', 'snoozed') AND t.check_in = 1)"
        )
        for row in rows:
            task = self.board.get(row["id"])
            link = self.db.one("SELECT * FROM cozyla_routines WHERE task_id = ?", (task.id,))
            routine = routines.get(link["routine_id"]) if link else None
            member = self._to_cozyla.get(task.assignee) if task.assignee else None
            keep = task.status in ("open", "snoozed") and is_routine(task) and member
            if not keep or (routine is not None and routine.member != member):
                if routine is not None:  # stopped, or someone else's now: made again below
                    await self.client.delete_routine(routine.id, today)
                self.db.execute("DELETE FROM cozyla_routines WHERE task_id = ?", (task.id,))
                link = routine = None
            if not keep or member is None or task.repeat is None:
                continue
            title, part = task.title[:50], part_of_day(self.board.time_of(task))
            schedule = to_wall(task.repeat, task.due_on or today)
            schedule = with_round_days(schedule, self.board.round_days(task), today)
            if routine is None:
                made = await self.client.create_routine(member, title, part, schedule)
                self.db.execute(
                    "INSERT INTO cozyla_routines (task_id, routine_id, last_run) VALUES (?, ?, ?) "
                    "ON CONFLICT(task_id) DO UPDATE SET routine_id = excluded.routine_id",
                    (task.id, made, self._last_run(task.id)),
                )
                continue
            icon = str(routine.raw.get("routineIcon") or "")
            same = (
                (routine.title, routine.part) == (title, part)
                and (
                    routine.schedule.every,
                    routine.schedule.count,
                    {d.strip() for d in routine.schedule.days.split(",") if d.strip()},
                )
                == (schedule.every, schedule.count, {d for d in schedule.days.split(",") if d})
                and not better_icon(icon, routine_icon(title))  # idea #25
            )
            if not same:
                await self.client.update_routine(routine, title, part, schedule, today)

    # ----- the morning and evening checks -----------------------------------------------------

    async def _checks(self, today: date, records: list[RoutineRecord]) -> int:
        if self.checks_by_themi:
            return 0
        now = clock.now().astimezone(self._tz())
        mine = {r["routine_id"] for r in self.db.query("SELECT routine_id FROM cozyla_routines")}
        sent = 0
        for member in self.store.list_members():
            uid = self._to_cozyla.get(member.id)
            if uid is None or not member.reachable:
                continue
            quiet = self._quiet_starts(member, now)
            evening = quiet - EVENING_BEFORE_QUIET
            for part in CHECKED_PARTS:
                start = (
                    now.replace(hour=MORNING_CHECK.hour, minute=0, second=0, microsecond=0)
                    if part == "Morning"
                    else evening
                )
                # The morning's check is no use once the evening starts (it went out at
                # 21:15, then 20:15, held until its deadline): it isn't sent then, and one
                # waiting lapses.
                end = (
                    min(
                        evening,
                        now.replace(
                            hour=MORNING_CHECK_ENDS.hour, minute=0, second=0, microsecond=0
                        ),
                    )
                    if part == "Morning"
                    else quiet
                )
                if not start <= now < end or self._checked(member, today, part):
                    continue
                theirs = [
                    r
                    for r in records
                    if r.member == uid and r.part == part and r.routine_id not in mine
                ]
                if not theirs:
                    continue
                self.db.execute(
                    "INSERT INTO routine_checks_sent (member_id, day, part) VALUES (?, ?, ?)",
                    (member.id, today.isoformat(), part),
                )
                still = [r for r in theirs if not r.completed]
                lift = ROUTINE_SIGNAL if not still else -ROUTINE_SIGNAL
                words = (
                    "done" if not still else f"not finished ({and_list([r.title for r in still])})"
                )
                self.services.energy.record(  # EM3: things done, theirs
                    member, "done", lift, f"{part.lower()} routine {words}"
                )
                if not still:
                    continue
                await self.services.outbox.send(
                    member,
                    CHECK_TEXT.format(part=part, items=_bullets(still)),
                    priority=Priority.NORMAL,
                    kind="routine",
                    buttons=self._buttons(still, today, part),
                    deadline=end - timedelta(minutes=15),
                    dedupe_key=f"routine-{part}-{today}",
                    expires=end,
                )
                sent += 1
        return sent

    @staticmethod
    def _buttons(still: list[RoutineRecord], day: date, part: str) -> list[Button]:
        """A tick for each item, and a way to leave the rest (idea #96: never one button)."""
        return [
            Button(
                f"✓ {r.title}"[:40], "routine", {"routine": r.routine_id, "day": day.isoformat()}
            )
            for r in still
        ] + [Button("Skip today", "routine", {"skip": part, "day": day.isoformat()})]

    async def on_button(self, event: InboundEvent) -> None:
        """A routine's button: tick it on the wall, and show what's left; or leave them."""
        assert event.button is not None
        if "skip" in event.button.payload:
            if event.button.message_id is not None:
                part = str(event.button.payload["skip"])
                await self.services.outbox.edit(
                    event.member, event.button.message_id, SKIPPED_TEXT.format(part=part)
                )
            return
        routine_id = int(event.button.payload["routine"])
        day = date.fromisoformat(str(event.button.payload["day"]))
        try:
            await self.client.check_routine(routine_id, day, True)
            records = await self.client.routine_records(day)
        except CozylaError as exc:
            log.warning("Couldn't tick routine %s on the wall: %s", routine_id, exc)
            text = "The wall couldn't be reached, so that isn't ticked yet. Try again in a bit?"
            if event.button.message_id is not None:
                await self.services.outbox.edit(event.member, event.button.message_id, text)
            return
        self._first_time(f"{routine_id}_{day}")
        ticked = next((r for r in records if r.routine_id == routine_id), None)
        part = ticked.part if ticked else "Morning"
        uid = self._to_cozyla.get(event.member.id) or (ticked.member if ticked else "")
        mine = {r["routine_id"] for r in self.db.query("SELECT routine_id FROM cozyla_routines")}
        still = [
            r
            for r in records
            if r.member == uid and r.part == part and not r.completed and r.routine_id not in mine
        ]
        if event.button.message_id is None:
            return
        if still:
            text = CHECK_TEXT.format(part=part, items=_bullets(still))
            await self.services.outbox.edit(
                event.member, event.button.message_id, text, self._buttons(still, day, part)
            )
        else:
            await self.services.outbox.edit(
                event.member, event.button.message_id, ALL_DONE_TEXT.format(part=part)
            )

    # ----- asked about (bugs #76 and #78) ---------------------------------------------------

    async def _today_of(self, member: Member) -> tuple[str | None, list[RoutineRecord]]:
        """Their uid on the wall (None: not a member there) and today's routine records."""
        members = await self.client.members()
        records = await self.client.routine_records(self.today())
        uid = next(
            (
                u
                for u, m in member_map(members, self.store.list_members()).items()
                if m == member.id
            ),
            None,
        )
        return uid, records

    async def titles_on(self, member: Member, part: str) -> list[str]:
        """Today's items on one part of their routine on the wall ([] if it can't be read)."""
        try:
            uid, records = await self._today_of(member)
        except CozylaError:
            return []
        return [r.title for r in records if uid is not None and r.member == uid and r.part == part]

    async def describe(self, member: Member, part: str) -> str:
        """Their routine on the wall today, for one part of the day or all three."""
        try:
            uid, records = await self._today_of(member)
        except CozylaError as exc:
            raise ToolFailed(f"The wall couldn't be reached ({exc}); say so.") from exc
        if uid is None:
            return f"{member.name} isn't a member on the wall, so they have no routines there."
        lines = []
        for each in [part] if part in PARTS else PARTS:
            items = [
                f"{r.title}{' (done)' if r.completed else ''}"
                for r in records
                if r.member == uid and r.part == each
            ]
            lines.append(
                f"{each} routine on the wall, today: {', '.join(items)}."
                if items
                else f"Nothing on the {each.lower()} routine on the wall today."
            )
        return " ".join(lines) + " Say it in words, as a short list."

    # ----- ticked by a device (H1) ---------------------------------------------------------

    async def open_matching(self, words: str) -> list[tuple[RoutineRecord, Member | None]]:
        """Today's items on the wall's routines with these words in the title, not yet
        ticked, and whose they are."""
        return [(r, m) for r, m in await self.open_items() if title_matches(words, r.title)]

    async def open_items(self) -> list[tuple[RoutineRecord, Member | None]]:
        """Items on the wall's routines not yet ticked, and whose they are, each for the day
        it is for its owner (F37a, bug #189: the dishwasher started at 12:08 am ticked
        Michael's Monday, though his Sunday runs to 4 am). An item nobody on the wall maps
        to is the admin's, on the admin's day; `record.day` is the day it's for. Themi's own
        check-ins are left out: they're tasks."""
        members = await self.client.members()
        mapped = member_map(members, self.store.list_members())
        mine = {r["routine_id"] for r in self.db.query("SELECT routine_id FROM cozyla_routines")}
        now, tz = clock.now(), self._tz()
        owners = {uid: self.store.get_member(member_id) for uid, member_id in mapped.items()}
        days = {uid: member_day(owner, now, tz) for uid, owner in owners.items()}
        nobodys = member_day(self._admin(), now, tz)
        found: list[tuple[RoutineRecord, Member | None]] = []
        for day in sorted({*days.values(), nobodys}):
            for record in await self.client.routine_records(day):
                if record.completed or record.routine_id in mine:
                    continue
                if days.get(record.member, nobodys) == day:
                    found.append((replace(record, day=day), owners.get(record.member)))
        return found

    async def tick(self, routine_id: int, day: date) -> None:
        """A device's tick (H1, F25a). A wall routine that is one of Themi's items (R1b) is
        ticked in Themi, which ticks the wall too, so Themi's routine knows it's done
        (F37a); anything else is ticked on the wall alone."""
        link = self.db.one(
            "SELECT item_id FROM routine_item_links WHERE wall_id = ?", (routine_id,)
        )
        routines = self.services.maybe(keys.routines)
        item = routines.item(link["item_id"]) if link and routines is not None else None
        if item is not None and routines is not None:
            await routines.tick_now(item, day)
        else:
            await self.client.check_routine(routine_id, day, True)
        self._first_time(f"{routine_id}_{day}")

    # ----- small things -------------------------------------------------------------------

    def _checked(self, member: Member, day: date, part: str) -> bool:
        return bool(
            self.db.one(
                "SELECT 1 FROM routine_checks_sent WHERE member_id = ? AND day = ? AND part = ?",
                (member.id, day.isoformat(), part),
            )
        )

    @staticmethod
    def _quiet_starts(member: Member, now: datetime) -> datetime:
        at = member.quiet_start
        start = now.replace(hour=at.hour, minute=at.minute, second=0, microsecond=0)
        return start + timedelta(days=1) if at < time(12) else start

    def _caught_up(self, task_id: int) -> None:
        self.db.execute(
            "UPDATE cozyla_routines SET last_run = ? WHERE task_id = ?",
            (self._last_run(task_id), task_id),
        )

    def _last_run(self, task_id: int) -> int:
        return self.db.scalar(
            "SELECT COALESCE(MAX(id), 0) FROM task_runs WHERE task_id = ?", (task_id,)
        )

    def _seen(self, record: str) -> bool:
        return bool(self.db.one("SELECT 1 FROM cozyla_routine_ticks WHERE record = ?", (record,)))

    def _first_time(self, record: str) -> bool:
        if self._seen(record):
            return False
        self.db.execute(
            "INSERT INTO cozyla_routine_ticks (record, seen_at) VALUES (?, ?)",
            (record, to_utc_iso(clock.now())),
        )
        return True

    def today(self) -> date:
        return clock.now().astimezone(self._tz()).date()

    def _tz(self) -> ZoneInfo:
        family = self.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")

    def _admin(self) -> Member:
        return next(m for m in self.store.list_members() if m.is_admin)


ROUTINE_WORDS = re.compile(
    r"\b(?:routines?|morning|afternoon|evening|tonight|every ?day|daily|bedtime)\b"
)


# F32b (bugs #171, #166): "my chores", "the chore chart", "the chore list" are the chart.
CHART_WORDS = re.compile(r"\b(?:chart|chores?|chore list)\b")
CHART_NOT_ROUTINE = (
    "They asked for the chore chart, not a routine. A task goes there with "
    "put_task_on_chore_chart (task_id); a routine item with put_task_on_chore_chart "
    "(routine_item). Nothing was added."
)


TAKE_TASKS = re.compile(r"\b(?:take|do|help with|pick up)\b.*\b(?:tasks?|chores?|jobs?)\b")
PERSONS_TASKS = re.compile(r"\b\w+'?s\s+(?:tasks|chores|jobs|to-?dos?)\b", re.IGNORECASE)


@staged_tool(
    "add_to_wall_routine",
    "Add an item to someone's morning, afternoon or evening routine on the Cozyla wall "
    "('add replace vacuum water to my evening routine tonight'). repeat: 'today' for just "
    "today or tonight, a schedule phrase ('every Tue and Thu'), or '' for every day. "
    "position: 'end', 'start', or 'after: <item>'; several at the start, in order: the "
    "first 'start', each next 'after: <the one before>'. Not a calendar event, a chore or "
    "a list. task_id: a one-off task moved into the routine ('I'll take Erin's vacuum task, "
    "put it in my evening routine'): it becomes this item on the asker's routine, and the "
    "task is closed. 0 for a new item.",
    {
        "title": {"type": "string"},
        "part": {"type": "string", "enum": list(PARTS)},
        "repeat": {"type": "string"},
        "position": {"type": "string"},
        "task_id": {"type": "integer"},
    },
)
async def add_to_wall_routine(ctx: ToolContext, args: dict[str, Any]) -> Proposal:
    if ctx.services.maybe(keys.wall_routines) is None:
        raise ToolFailed("The wall's routines aren't connected.")
    title = " ".join(str(args["title"]).split())[:50]
    if not title:
        raise ToolFailed("A routine item needs a name.")
    phrase = " ".join(str(args["repeat"]).split())
    said = name_key(ctx.request_text)
    if phrase.lower() in (ONCE, "tonight", "just today"):
        phrase, once = "", True
    else:
        once = not phrase and bool(JUST_TODAY.search(said))  # '' is every day (bug #38)
    once = once and not EVERY_DAY.search(said)
    if phrase:
        try:
            repeat = parse(phrase, ctx.services.get(keys.wall_routines).today())
        except RepeatError as exc:
            raise ToolFailed(str(exc)) from exc
        if not wall_can_say(repeat):
            raise ToolFailed("The wall's routines can't repeat like that; try 'every Tue and Thu'.")
    when = ", just today" if once else f", {phrase}" if phrase else ", every day"
    position = " ".join(str(args.get("position") or "end").split()).lower() or "end"
    if position not in ("start", "end") and not position.startswith("after:"):
        raise ToolFailed("position: 'start', 'end' or 'after: <item>'.")
    if (not int(args.get("task_id") or 0) and PERSONS_TASKS.search(title)) or (
        not ROUTINE_WORDS.search(said) and TAKE_TASKS.search(said)
    ):  # bug #147: "What tasks from Erin could I take?" became a routine called "Erin's tasks"
        raise ToolFailed(
            "They didn't ask about a routine. If they want a partner's tasks to take on, "
            "use tasks_i_could_take; otherwise answer with the tasks."
        )
    if CHART_WORDS.search(said) and not ROUTINE_WORDS.search(said):
        raise ToolDeclined(CHART_NOT_ROUTINE)  # F32b
    if asked_to_remove(ctx.request_text):  # F33d
        part = str(args["part"])
        already_there(title, part, await _titles_on(ctx, part, None))
    if not int(args.get("task_id") or 0):  # F32b: an item like one on it for that day
        part = str(args["part"])
        on_day = ctx.services.get(keys.wall_routines).today() if once else None
        like_one_there(title, part, await _titles_on(ctx, part, on_day))
    moved = _moved_task(ctx, int(args.get("task_id") or 0), title, said)
    words = [w for w in name_key(title).split() if len(w) > 2]
    asked = "routine" in said and (
        all(w in said for w in words) or (moved is not None and bool(MOVED.search(said)))
    )
    instead = ""
    if moved is not None:  # F31b (bug #166): named by its title, never its number
        same = name_key(moved.title) == name_key(title)
        instead = (
            f", moved from {board_list(ctx, moved)}"
            if same
            else f", in place of the task {moved.title}"
        )
    proposal = Proposal(
        ADD_CATEGORY,
        f"{title} for the {str(args['part']).lower()} routine{when}{instead}",
        ADD_EXECUTOR,
        {
            "title": title,
            "part": args["part"],
            "repeat": phrase,
            "once": once,
            "position": position,
            "task_id": moved.id if moved else 0,
        },
    )
    return replace(proposal, requested=asked)


async def _titles_on(ctx: ToolContext, part: str, day: date | None) -> list[str]:
    """The items on their routine for this part of the day: the wall's, and Themi's own
    (only those for `day`, when it's just one day)."""
    titles = await ctx.services.get(keys.wall_routines).titles_on(ctx.member, part)
    routines = ctx.services.maybe(keys.routines)
    ours = routines.find(ctx.member, part) if routines is not None else None
    if routines is not None and ours is not None:
        titles += [i.title for i in routines.items(ours) if day is None or i.applies(day)]
    return titles


def like_one_there(title: str, part: str, titles: list[str]) -> None:
    """F32b (bug #171): "replace vacuum water" is "Refill the vacuum's clean water", which
    is on the evening routine already: the same words, or two of three letters or more."""
    for each in titles:
        if (
            name_key(each) == name_key(title)
            or title_matches(title, each)
            or words_in_common(title, each) >= 2
        ):
            raise ToolDeclined(
                f"{each} is on the {part.lower()} routine already. Nothing was added."
            )


def board_list(ctx: ToolContext, task: Task) -> str:
    board = ctx.services.maybe(keys.taskboard)
    return board.whose_list(task) if board is not None else "its list"


def _moved_task(ctx: ToolContext, task_id: int, title: str, said: str) -> Task | None:
    """The task a routine item takes the place of: the one asked for by id. Said as moving a
    task with no id, an open task like it is named back, so the model can pass it rather
    than make a second item beside it (bug #133)."""
    board = ctx.services.maybe(keys.taskboard)
    if board is None:
        return None
    if task_id:
        try:
            task = board.get(task_id)
        except NotFound as exc:
            raise ToolFailed("There's no task with that number.") from exc
        if task.status not in ("open", "snoozed"):
            raise ToolFailed(f"Task {task_id} is already done or closed.")
        if task.repeats:
            raise ToolFailed(
                f"Task {task_id} is a repeating chore: its schedule is its own "
                "(set_task_schedule), so it isn't moved into a routine."
            )
        return task
    if not MOVED.search(said):
        return None
    like = {
        t.id: t
        for member in ctx.services.store.list_members()
        for t in board.open_for(member)
        if not t.repeats and title_matches(title, t.title)
    }
    if not like:
        return None
    named = "; ".join(f"task {t.id} on {board.whose_list(t)}: {t.title}" for t in like.values())
    raise ToolFailed(
        f"Nothing added yet. An open task is like it ({named}). If that's the task they're "
        "moving, call again with its task_id: it becomes this routine item and the task "
        "closes. If not, ask them which they mean."
    )


@tool(
    "show_routine",
    "Read someone's routine on the Cozyla wall, as it is today: its items in order, and "
    "which are done. part: 'Morning', 'Afternoon' or 'Evening', or '' for all three. For "
    "'what's my morning routine?'; not the day's calendar.",
    {"part": {"type": "string", "enum": ["", *PARTS]}},
)
async def show_routine(ctx: ToolContext, args: dict[str, Any]) -> str:
    if ctx.services.maybe(keys.wall_routines) is None:
        raise ToolFailed("The wall's routines aren't connected.")
    return await ctx.services.get(keys.wall_routines).describe(ctx.member, str(args["part"]))


def _display_order(routine: Routine) -> float:
    return float(routine.raw.get("displayOrder") or 0)


def _bullets(still: list[RoutineRecord]) -> str:
    return "\n".join(f"- {r.title}" for r in still)
