"""What a run of the dishwasher does (H1, Erin's idea #4), as `themi_home.machines` tells it.

- A cycle starting checks off today's dishwasher item on the wall's routines
  (C3) and any open Themi task about the dishwasher. Each goes through the
  `dishwasher_done` category, to whoever's item it is: a card to say yes to,
  until a rule makes it automatic.

Once a day (`devices.dishwasher_pace`), fewer runs this week than usual is a
gentle "running behind" sign for everyone, as device activity, which each
person can switch off. The words carry the counts; people never see a score.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from themi import clock
from themi.accounts import Device, Member
from themi.autonomy import ExecutionContext
from themi.core.services import Services
from themi.localtime import member_day_start, to_utc_iso
from themi.modules.mirrors import MirrorError
from themi.standard.tasks import TaskBoard, clock_words
from themi_google.events import title_matches
from themi_home import keys
from themi_home.machines import CycleEvent, Machines

log = logging.getLogger(__name__)

CATEGORY, EXECUTOR = "dishwasher_done", "devices.dishwasher_done"
WORDS = "dishwasher"  # the routine items and tasks a cycle checks off
RECENT = timedelta(days=7)
USUAL_OVER = timedelta(days=28)  # at most this much before the recent week
ENOUGH_HISTORY = timedelta(days=7)  # at least this much before it
BEHIND = 0.6  # fewer than this share of the usual runs is behind
MIN_USUAL = 2.0  # below this many a week, a quiet week says little
PACE_SIGNAL = -0.5  # EM3: no longer recorded (kept for its old notes)
PACE_FROM = time(18)  # the day's read comes in the evening, once most runs would be in


class Dishwasher:
    def __init__(self, services: Services, board: TaskBoard, machines: Machines) -> None:
        self.services = services
        self.board = board
        self.machines = machines
        self.store = services.store
        self.db = services.store.db

    def install(self) -> None:
        self.services.autonomy.executors.register(EXECUTOR)(self._execute)
        self.services.provide(keys.dishwasher, self)
        self.machines.listen(("dishwasher",), self.on_event)

    # ----- checking things off ---------------------------------------------------------

    async def on_event(self, event: CycleEvent) -> None:
        if event.began:
            await self._started()

    async def _started(self) -> None:
        tz = self._tz()
        at = clock_words(clock.now().astimezone(tz))
        for title, member, payload, day in await self._to_check_off():
            await self.services.autonomy.stage(
                CATEGORY,
                member,
                f"The dishwasher started at {at}: check off {title}",
                payload,
                EXECUTOR,
                expires=member_day_start(member, day + timedelta(days=1), tz),
            )

    async def _to_check_off(self) -> list[tuple[str, Member, dict[str, Any], date]]:
        """What a cycle starting checks off, whose each is, and the day it's for: the
        owner's day (F37a, bug #189: a run at 12:08 am is still Michael's Sunday until his
        day ends at 4 am), not the calendar's."""
        found: list[tuple[str, Member, dict[str, Any], date]] = []
        wall = self.services.maybe(keys.wall_routines)
        if wall is not None:
            try:
                items = await wall.open_matching(WORDS)
            except MirrorError as exc:
                log.warning("The wall's routines couldn't be read for the dishwasher: %s", exc)
                items = []
            for record, member in items:
                found.append(
                    (
                        f"{record.title} on the wall",
                        member or self._admin(),
                        {"routine": record.routine_id, "day": record.day.isoformat()},
                        record.day,
                    )
                )
        rows = self.db.query(
            "SELECT id FROM tasks WHERE status IN ('open', 'snoozed') "
            f"AND {self.board.shown()}"  # F26c: a split task's parts, not it
        )
        for row in rows:
            task = self.board.get(row["id"])
            if not title_matches(WORDS, task.title):
                continue
            day = self.board.doer_today(task)
            if task.due_on is not None and task.due_on > day:
                continue
            member = self.store.get_member(task.assignee) if task.assignee else self._admin()
            found.append((task.title, member, {"task": task.id}, day))
        return found

    async def _execute(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        if "task" in payload:
            task = self.board.get(int(payload["task"]))
            await self.board.complete(task.id, ctx.member)
            return f"Checked off {task.title}."
        wall = self.services.maybe(keys.wall_routines)
        if wall is None:
            return "The wall's routines aren't connected any more, so nothing was ticked."
        await wall.tick(int(payload["routine"]), date.fromisoformat(str(payload["day"])))
        return "Ticked it on the wall."

    # ----- the pace -------------------------------------------------------------------

    async def pace(self) -> bool:
        """Scheduler job: once a day, from the evening, fewer runs than usual this week is
        a small dip for everyone. Returns whether it sent the signal."""
        now = clock.now()
        local = now.astimezone(self._tz())
        if local.time() < PACE_FROM:
            return False
        today = local.date().isoformat()
        if self.db.one("SELECT 1 FROM dishwasher_pace WHERE day = ?", (today,)):
            return False
        reading = self.reading(now)
        if reading is None:
            return False
        runs, usual = reading
        self.db.execute(
            "INSERT INTO dishwasher_pace (day, runs, usual) VALUES (?, ?, ?)", (today, runs, usual)
        )
        if usual < MIN_USUAL or runs >= usual * BEHIND:
            return False
        ran = f"ran {_times(runs)}" if runs else "hasn't run"
        note = f"the dishwasher {ran} this week, fewer than usual (about {_times(round(usual))})"
        # EM3: no longer a signal. It can't say who, and it docked everyone; its pace row
        # stays (the calibration log's household context).
        log.info("Dishwasher pace: %s", note)
        return True

    def reading(self, now: datetime) -> tuple[int, float] | None:
        """(runs in the last week, the usual runs a week before it), or None without a
        week of history before this one."""
        devices = self.devices()
        if not devices:
            return None
        week_start = now - RECENT
        known_since = min(d.created_at for d in devices)
        history = min(USUAL_OVER, week_start - known_since)
        if history < ENOUGH_HISTORY:
            return None
        ids = [d.id for d in devices]
        marks = ", ".join("?" for _ in ids)

        def count(start: datetime, end: datetime) -> int:
            return self.db.scalar(
                f"SELECT COUNT(*) FROM appliance_cycles WHERE device_id IN ({marks}) "
                "AND started_at >= ? AND started_at < ?",
                (*ids, to_utc_iso(start), to_utc_iso(end)),
            )

        before = count(week_start - history, week_start)
        return count(week_start, now), before * (RECENT / history)

    def status_line(self) -> str:
        """CK6: one line for cleanup company: running now, or when it last finished."""
        devices = self.devices()
        if not devices:
            return ""
        marks = ", ".join("?" for _ in devices)
        row = self.db.one(
            f"SELECT started_at, ended_at FROM appliance_cycles WHERE device_id IN ({marks}) "
            "ORDER BY started_at DESC LIMIT 1",
            tuple(d.id for d in devices),
        )
        if row is None:
            return ""
        if row["ended_at"] is None:
            return "The dishwasher is running now."
        ended = datetime.fromisoformat(row["ended_at"]).astimezone(self._tz())
        if ended.date() == self._today():
            return f"The dishwasher last finished at {clock_words(ended)}."
        return f"The dishwasher last finished on {ended.strftime('%A')}."

    # ----- small things -------------------------------------------------------------------

    def devices(self) -> list[Device]:
        """The dishwashers, whatever reads them."""
        return [d for d in self.store.list_devices() if d.appliance == "dishwasher"]

    def _today(self) -> date:
        return clock.now().astimezone(self._tz()).date()

    def _tz(self) -> ZoneInfo:
        family = self.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")

    def _admin(self) -> Member:
        return next(m for m in self.store.list_members() if m.is_admin)


def _times(count: int) -> str:
    return {1: "once", 2: "twice"}.get(count, f"{count} times")
