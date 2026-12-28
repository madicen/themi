"""Routines kept in Themi (R1a, Erin's idea #79).

Each person has routines: a name and a time window, local time. Everyone starts
with Morning (8 to 12), Afternoon (12 to 5) and Evening (5 until an hour before
their quiet hours, as C3's evening check), and can add, re-time, rename or
remove them in chat. A routine's items apply every day, on set days, or just
one day, and are ticked once a day.

The check (the `routines.check` job): once a routine's window ends, if any of
today's items are open, one message lists them, with a button per item and
"Skip today", as C3's checks. All done: nothing is sent. A tick made anywhere (the
check's buttons, chat, a display) changes the check: what's still open, or all done; a
check still waiting to go is written again as it goes (F23b). Each check feeds the
energy model as device activity (a small lift or dip, in words), which each
person can switch off.

Changes to your own routines are done when asked. An item for someone else's
routine goes through `routine_item_add`. A display's own routines (C3) are its module's.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from themi import clock, region
from themi.accounts import Member
from themi.autonomy import ExecutionContext
from themi.channels.events import Button, InboundEvent
from themi.channels.kinds import ROUTINE_MESSAGE
from themi.channels.outbox import Priority
from themi.core import groups, keys
from themi.core.services import Services
from themi.core.tools import (
    Done,
    Proposal,
    ToolContext,
    ToolDeclined,
    ToolFailed,
    in_their_words,
    staged_tool,
    tool,
)
from themi.core.wording import (
    and_list,
    names_title,
    near_twin,
    title_matches,
    words_in_common,
)
from themi.energy.model import THINGS_DONE
from themi.localtime import member_day, to_utc_iso
from themi.modules import STAYS_HOME, Module, ModuleContext, Said, icons
from themi.modules.groups import TASKS
from themi.standard import praise
from themi.standard.lists import name_key
from themi.standard.praise import TasksPreferences
from themi.storage.digest import digest

log = logging.getLogger(__name__)

DEFAULTS = (
    ("Morning", time(8), time(12)),
    ("Afternoon", time(12), time(17)),
    ("Evening", time(17), None),
)
# A check this long after its window ended isn't sent, and one waiting lapses: Morning's
# at 5 pm, when the evening starts (idea #96).
CHECK_LATE = timedelta(hours=5)
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
ADD_CATEGORY, ADD_EXECUTOR = "routine_item_add", "routines.add_item"
KIND = "routine"  # the outbox kind, as C3's checks
CHECK_KEY = re.compile(r"routine-r(\d+)-(\d{4}-\d{2}-\d{2})")  # Themi's own, not C3's
TICKED_TEXT = "Marked done: {title}. {praise}"  # a tick on the check, said with a warm word


# CR10a: shared with a display's routines, which import them from here.
EVENING_BEFORE_QUIET = timedelta(hours=1)
CHECK_TEXT = "{part} routine, still open:\n{items}\nDone already?"  # a list (idea #46)
ALL_DONE_TEXT = "{part} routine: all done."
SKIPPED_TEXT = "{part} routine: left for today."
ROUTINE_SIGNAL = 0.5  # a part of the day done, or not: a small lift or dip


# F33d (reply 237): a message asking to take something off, and nothing on (a swap)
REMOVING = re.compile(r"\b(?:remove|delete|drop|get rid of|take\b.*\boff)\b")
ADDING = re.compile(r"\b(?:add|put|swap|switch|replace|instead|move|new)\b")


def asked_to_remove(said: str) -> bool:
    """They asked to take an item off, and nothing on: an add of an item that's there
    already is the model's muddle, not what they want (reply 237 made a card for one)."""
    return bool(REMOVING.search(name_key(said))) and not ADDING.search(name_key(said))


def already_there(title: str, routine: str, titles: list[str]) -> None:
    """F33d: decline an add, in a message asking to remove, of an item already on it."""
    for each in titles:
        if name_key(each) == name_key(title) or title_matches(title, each):
            raise ToolDeclined(
                f"{each} is already on the {routine} routine, and they asked to remove "
                "something. Use remove_routine_item."
            )


@dataclass(frozen=True)
class Routine:
    id: int
    member_id: int
    name: str
    starts: time
    ends: time | None  # None: until an hour before quiet hours


@dataclass(frozen=True)
class Item:
    id: int
    routine_id: int
    title: str
    days: tuple[int, ...]  # empty: every day
    only_on: date | None

    def applies(self, day: date) -> bool:
        if self.only_on is not None:
            return day == self.only_on
        return not self.days or day.weekday() in self.days

    def when(self) -> str:
        if self.only_on is not None:
            return f"just {self.only_on:%A %-d %B}"
        if not self.days:
            return "every day"
        return "on " + and_list([DAY_NAMES[d] + "s" for d in self.days])


def _routine(row: dict[str, Any]) -> Routine:
    return Routine(
        row["id"],
        row["member_id"],
        row["name"],
        time.fromisoformat(row["starts"]),
        time.fromisoformat(row["ends"]) if row["ends"] else None,
    )


def _item(row: dict[str, Any]) -> Item:
    return Item(
        row["id"],
        row["routine_id"],
        row["title"],
        tuple(json.loads(row["days"])),
        date.fromisoformat(row["only_on"]) if row["only_on"] else None,
    )


def clock_text(at: time) -> str:
    return region.clock(at)


class Routines:
    def __init__(self, services: Services) -> None:
        self.services = services
        self.store = services.store
        self.db = services.store.db
        # Told of each tick made in Themi, so a display shows it at once (R1b).
        self.tick_listeners: list[Callable[[Item, date], Awaitable[None]]] = []
        # BO6b: what changes a routine's steps for a day (burnout mode's short version, and a
        # step someone has for another), each given the steps so far.
        # HH19: a module's word that a routine isn't on at a time (one done with a child who's at
        # their other home then)
        self.waits: list[Callable[[int, datetime], bool]] = []
        self.shown_as: list[Callable[[Routine, date, list[Item]], list[Item]]] = []

    def install(self) -> None:
        self.services.provide(keys.routines, self)
        self.services.button_handlers["routine_item"] = self.on_button
        self.services.outbox.refreshers[KIND] = self._as_it_stands
        self.services.autonomy.executors.register(ADD_EXECUTOR)(self._execute_add)
        for each in (show_routines, set_routine, remove_routine, add_routine_item,
                     remove_routine_item, tick_routine_item):  # fmt: skip
            self.services.tools.register(each)

    # ----- routines ---------------------------------------------------------------------

    def of(self, member: Member) -> list[Routine]:
        """Their routines, by start time; the three defaults the first time."""
        if not self.db.one("SELECT 1 FROM routines WHERE member_id = ?", (member.id,)):
            for name, starts, ends in DEFAULTS:
                self._insert(member, name, starts, ends)
        rows = self.db.query(
            "SELECT * FROM routines WHERE member_id = ? ORDER BY starts, id", (member.id,)
        )
        return [_routine(r) for r in rows]

    def find(self, member: Member, name: str) -> Routine | None:
        wanted = name_key(name).removesuffix(" routine").strip()
        return next((r for r in self.of(member) if name_key(r.name) == wanted), None)

    def set(
        self, member: Member, name: str, starts: time, ends: time | None, new_name: str = ""
    ) -> tuple[Routine, bool]:
        """Add a routine, or re-time (and rename) one. Returns it, and whether it's new."""
        if ends is not None and ends <= starts:
            raise ValueError("A routine has to end after it starts, on the same day.")
        found = self.find(member, name)
        if found is None:
            return self._insert(member, name, starts, ends), True
        title = (new_name or found.name).strip()[:40]
        if title.lower() != found.name.lower() and self.find(member, title):
            raise ValueError(f"There's already a routine called {title}.")
        self.db.execute(
            "UPDATE routines SET name = ?, starts = ?, ends = ? WHERE id = ?",
            (title, starts.strftime("%H:%M"), ends.strftime("%H:%M") if ends else None, found.id),
        )
        return self.get(found.id), False

    def remove(self, routine: Routine) -> None:
        self.db.execute("DELETE FROM routines WHERE id = ?", (routine.id,))

    def window(self, routine: Routine, member: Member) -> str:
        ends = clock_text(routine.ends) if routine.ends else "an hour before your quiet hours"
        return f"{clock_text(routine.starts)} to {ends}"

    def _insert(self, member: Member, name: str, starts: time, ends: time | None) -> Routine:
        routine_id = self.db.execute(
            "INSERT INTO routines (member_id, name, starts, ends, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                member.id,
                " ".join(name.split())[:40],
                starts.strftime("%H:%M"),
                ends.strftime("%H:%M") if ends else None,
                to_utc_iso(clock.now()),
            ),
        )
        return self.get(routine_id)

    def get(self, routine_id: int) -> Routine:
        row = self.db.one("SELECT * FROM routines WHERE id = ?", (routine_id,))
        assert row is not None
        return _routine(row)

    # ----- items ------------------------------------------------------------------------

    def mark(self) -> str:
        """F103e: changes whenever a routine, a step or a tick does (one short digest)."""
        rows = [
            self.db.query("SELECT id, member_id, name, starts, ends FROM routines ORDER BY id"),
            self.db.query(
                "SELECT id, routine_id, title, days, only_on, position FROM routine_items "
                "ORDER BY id"
            ),
            self.db.query("SELECT COUNT(*) AS n, MAX(ticked_at) AS last FROM routine_ticks"),
        ]
        return digest(rows)

    def item(self, item_id: int) -> Item | None:
        row = self.db.one("SELECT * FROM routine_items WHERE id = ?", (item_id,))
        return _item(row) if row else None

    def items(self, routine: Routine) -> list[Item]:
        rows = self.db.query(
            "SELECT * FROM routine_items WHERE routine_id = ? ORDER BY position, id", (routine.id,)
        )
        return [_item(r) for r in rows]

    def add_item(
        self, routine: Routine, title: str, days: tuple[int, ...] = (), only_on: date | None = None
    ) -> Item:
        position = self.db.scalar(
            "SELECT COALESCE(MAX(position), 0) + 1 FROM routine_items WHERE routine_id = ?",
            (routine.id,),
        )
        item_id = self.db.execute(
            "INSERT INTO routine_items (routine_id, title, days, only_on, position, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                routine.id,
                " ".join(title.split())[:50],
                json.dumps(sorted(set(days))),
                only_on.isoformat() if only_on else None,
                position,
                to_utc_iso(clock.now()),
            ),
        )
        row = self.db.one("SELECT * FROM routine_items WHERE id = ?", (item_id,))
        assert row is not None
        return _item(row)

    def near_items(self, member: Member, title: str, routine: Routine | None = None) -> list[Item]:
        """Items that are most likely the one meant under other words (F33c, reply 237:
        "regular cat feeders" for "Refill cat feeders"), in this routine or all of theirs."""
        each = [routine] if routine else self.of(member)
        return [i for r in each for i in self.items(r) if near_twin(title, i.title)]

    def find_item(self, member: Member, title: str, routine: Routine | None = None) -> Item | None:
        for each in [routine] if routine else self.of(member):
            items = [*self.items(each), *self.today_items(each, self.today(member))]
            found = next((i for i in items if title_matches(title, i.title)), None)
            if found is not None:
                return found
        return None

    def heard_item(self, item: Item, title: str, days: tuple[int, ...], routine: Routine) -> None:
        """AR8b: changed where it's mirrored: its words, its days, or the routine it's in."""
        self.db.execute(
            "UPDATE routine_items SET title = ?, days = ?, routine_id = ? WHERE id = ?",
            (title[:50], json.dumps(list(days)), routine.id, item.id),
        )

    def remove_item(self, item: Item) -> None:
        self.db.execute("DELETE FROM routine_items WHERE id = ?", (item.id,))

    def tick(self, item: Item, day: date) -> None:
        self.db.execute(
            "INSERT OR IGNORE INTO routine_ticks (item_id, day, ticked_at) VALUES (?, ?, ?)",
            (item.id, day.isoformat(), to_utc_iso(clock.now())),
        )

    async def tick_now(self, item: Item, day: date) -> None:
        """A tick made in Themi (a button, chat), passed on to whoever listens."""
        self.tick(item, day)
        for listener in self.tick_listeners:
            try:
                await listener(item, day)
            except Exception:
                log.warning("A routine tick listener failed for item %s", item.id, exc_info=True)

    def untick(self, item: Item, day: date) -> bool:
        """Unticked away from Themi (a display, F31a). True if there was a tick."""
        found = self.ticked(item, day)
        self.db.execute(
            "DELETE FROM routine_ticks WHERE item_id = ? AND day = ?", (item.id, day.isoformat())
        )
        return found

    def ticked(self, item: Item, day: date) -> bool:
        return self.ticked_at(item, day) is not None

    def ticked_at(self, item: Item, day: date) -> datetime | None:
        row = self.db.one(
            "SELECT ticked_at FROM routine_ticks WHERE item_id = ? AND day = ?",
            (item.id, day.isoformat()),
        )
        return datetime.fromisoformat(row["ticked_at"]) if row else None

    def named_groups(self, member: Member, text: str) -> set[str]:
        """F60a (bug #260): "Check off take meds" names an item of their routines still open
        today, so the routines' tools come with it, whatever the other words call for."""
        if not self.db.one("SELECT 1 FROM routines WHERE member_id = ?", (member.id,)):
            return set()  # `of` would make the defaults: a message mustn't
        day = self.today(member)
        for routine in self.of(member):
            for item in self._still(routine, day):
                if names_title(text, item.title):
                    return {groups.ROUTINES.name}
        return set()

    def today_items(self, routine: Routine, day: date, *, whole: bool = False) -> list[Item]:
        """The day's steps, as they're to be shown; `whole`: all of its own, and no others."""
        items = [i for i in self.items(routine) if i.applies(day)]
        for change in self.shown_as if not whole else []:
            items = change(routine, day, items)
        return items

    async def _execute_add(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        member = self.store.get_member(int(payload["member"]))
        routine = self.find(member, str(payload["routine"]))
        if routine is None:
            return f"{member.name} has no {payload['routine']} routine any more."
        only = date.fromisoformat(payload["only_on"]) if payload.get("only_on") else None
        item = self.add_item(routine, str(payload["title"]), tuple(payload["days"]), only)
        return f"Added {item.title} to {member.name}'s {routine.name} routine, {item.when()}."

    # ----- the check --------------------------------------------------------------------

    async def check(self) -> int:
        """Scheduler job: each routine whose window has ended today gets its check, once.
        Returns how many messages were sent."""
        tz = self._tz()
        now = clock.now().astimezone(tz)
        sent = 0
        for member in self.store.list_members():
            if not member.reachable:
                continue
            for routine in self.of(member):
                end = self._end(routine, member, now)
                if not end <= now < end + CHECK_LATE:
                    continue
                today = member_day(member, now, tz)  # F34j
                if self.db.one(
                    "SELECT 1 FROM routine_day_checks WHERE routine_id = ? AND day = ?",
                    (routine.id, today.isoformat()),
                ):
                    continue
                self.db.execute(
                    "INSERT INTO routine_day_checks (routine_id, day) VALUES (?, ?)",
                    (routine.id, today.isoformat()),
                )
                items = self.today_items(routine, today)
                if not items or self.waiting(routine, end):
                    continue
                still = [i for i in items if not self.ticked(i, today)]
                words = (
                    "done" if not still else f"not finished ({and_list([i.title for i in still])})"
                )
                self.services.energy.record(  # EM3: things done, theirs
                    member,
                    "done",
                    ROUTINE_SIGNAL if not still else -ROUTINE_SIGNAL,
                    f"{routine.name.lower()} routine {words}",
                )
                if not still:
                    continue
                await self.services.outbox.send(
                    member,
                    CHECK_TEXT.format(part=routine.name, items=_bullets(still)),
                    priority=Priority.NORMAL,
                    kind=KIND,
                    buttons=_buttons(routine, still, today),
                    deadline=end + timedelta(minutes=15),
                    dedupe_key=_check_key(routine, today),
                    expires=end + CHECK_LATE,
                )
                sent += 1
        return sent

    def waiting(self, routine: Routine, at: datetime) -> bool:
        """HH19: one a module says isn't on now: nothing asks about it, or counts it."""
        return any(waits(routine.id, at) for waits in self.waits)

    async def show_tick(self, item: Item, day: date) -> None:
        """A tick made away from the check (a display, chat): the check sent for that day
        shows what's still open, unless they skipped it (bug #129)."""
        for routine in self._showing(item, day):
            await self._show_check(routine, day)

    def _showing(self, item: Item, day: date) -> list[Routine]:
        """Its own routine, and any it's shown in for now (BO6b)."""
        own = self.get(item.routine_id)
        others = (r for m in self.store.list_members() if m.reachable for r in self.of(m))
        return [
            own,
            *(r for r in others if r.id != own.id and item in self.today_items(r, day)),
        ]

    async def _show_check(self, routine: Routine, day: date) -> None:
        check = self.db.one(
            "SELECT skipped_at FROM routine_day_checks WHERE routine_id = ? AND day = ?",
            (routine.id, day.isoformat()),
        )
        if check is None or check["skipped_at"]:
            return
        row = self.services.outbox.last(
            member_id=routine.member_id, key=_check_key(routine, day), status="sent"
        )
        if row is None or row["telegram_message_id"] is None:
            return
        member = self.store.get_member(routine.member_id)
        still = self._still(routine, day)
        if still:
            text = CHECK_TEXT.format(part=routine.name, items=_bullets(still))
            buttons = _buttons(routine, still, day)
        else:
            text, buttons = ALL_DONE_TEXT.format(part=routine.name), []
        await self.services.outbox.edit(member, row["telegram_message_id"], text, buttons)

    def _as_it_stands(
        self, member: Member, row: dict[str, Any]
    ) -> str | tuple[str, list[Button]] | None:
        """A held check, written again as it goes: ticks made since are left off, and with
        nothing left it isn't sent. A display's own checks go as they are."""
        key = str(row["dedupe_key"] or "")
        found = CHECK_KEY.fullmatch(key)
        if found is None:
            return str(row["text"])
        stored = self.db.one("SELECT * FROM routines WHERE id = ?", (int(found.group(1)),))
        if stored is None:
            return None  # removed since
        routine = _routine(stored)
        day = date.fromisoformat(found.group(2))
        still = self._still(routine, day)
        if not still:
            return None
        return CHECK_TEXT.format(part=routine.name, items=_bullets(still)), _buttons(
            routine, still, day
        )

    def _still(self, routine: Routine, day: date) -> list[Item]:
        return [i for i in self.today_items(routine, day) if not self.ticked(i, day)]

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        payload = event.button.payload
        routine = self.db.one(
            "SELECT * FROM routines WHERE id = ? AND member_id = ?",
            (int(payload["routine"]), event.member.id),
        )
        message = event.button.message_id
        if routine is None:
            return
        found = _routine(routine)
        day = date.fromisoformat(str(payload["day"]))
        if payload.get("skip"):
            self.db.execute(
                "UPDATE routine_day_checks SET skipped_at = ? WHERE routine_id = ? AND day = ?",
                (to_utc_iso(clock.now()), found.id, day.isoformat()),
            )
            if message is not None:
                await self.services.outbox.edit(
                    event.member, message, SKIPPED_TEXT.format(part=found.name)
                )
            return
        each = [*self.items(found), *self.today_items(found, day)]
        item = next((i for i in each if i.id == int(payload["item"])), None)
        said = ""
        if item is not None and not self.ticked(item, day):
            await self.tick_now(item, day)
            if self.services.store.preferences(
                event.member.id, TasksPreferences
            ).done_praise:  # a warm word, as for a task (F19b)
                said = TICKED_TEXT.format(title=item.title, praise=praise.word(f"r{item.id}"))
        still = self._still(found, day)
        if message is None:
            return
        if still:
            text = CHECK_TEXT.format(part=found.name, items=_bullets(still))
            await self.services.outbox.edit(
                event.member,
                message,
                f"{said}\n\n{text}" if said else text,
                _buttons(found, still, day),
            )
        else:
            text = ALL_DONE_TEXT.format(part=found.name)
            await self.services.outbox.edit(
                event.member, message, f"{said} {text}" if said else text
            )

    # ----- small things -------------------------------------------------------------------

    def describe(self, member: Member, day: date | None = None) -> str:
        """Their routines for one day (F40a, bug #195): that day first, only the items that
        apply that day, "done" only today, and the empty routines named once at the end."""
        today = self.today(member)
        day = day or today
        which = f"today, {day:%A %-d %B}" if day == today else f"{day:%A %-d %B}"
        lines, empty = [], []
        for routine in self.of(member):
            items = [
                f"{i.title}{' (done)' if day == today and self.ticked(i, day) else ''}"
                for i in dict.fromkeys(
                    [*self.today_items(routine, day, whole=True), *self.today_items(routine, day)]
                )
            ]
            if not items:
                empty.append(routine.name)
                continue
            lines.append(f"{routine.name} ({self.window(routine, member)}): {', '.join(items)}.")
        if not lines:
            return f"{member.name}'s routines in Themi have nothing on them for {which}."
        if empty:
            that = "today" if day == today else "that day"
            verb = "has" if len(empty) == 1 else "have"
            them = "it" if len(empty) == 1 else "them"
            lines.append(f"{and_list(empty)} {verb} nothing on {them} {that}.")
        return f"{member.name}'s routines in Themi for {which}: " + " ".join(lines)

    def ends_at(self, routine: Routine, member: Member, now: datetime) -> datetime:
        """When the routine's window ends on `now`'s day (KL3: a display's picture tiles)."""
        return self._end(routine, member, now)

    def _end(self, routine: Routine, member: Member, now: datetime) -> datetime:
        if routine.ends is not None:
            return now.replace(
                hour=routine.ends.hour, minute=routine.ends.minute, second=0, microsecond=0
            )
        at = member.quiet_start
        quiet = now.replace(hour=at.hour, minute=at.minute, second=0, microsecond=0)
        if at < time(12):
            quiet += timedelta(days=1)
        return quiet - EVENING_BEFORE_QUIET

    def owner(self, item: Item) -> Member:
        return self.store.get_member(self.get(item.routine_id).member_id)

    def today(self, member: Member | None = None) -> date:
        """The family's date, or the day it is for `member` (F34j: their rollover)."""
        if member is not None:
            return member_day(member, clock.now(), self._tz())
        return clock.now().astimezone(self._tz()).date()

    def _tz(self) -> ZoneInfo:
        family = self.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")


def _check_key(routine: Routine, day: date) -> str:
    return f"routine-r{routine.id}-{day.isoformat()}"


def _bullets(items: list[Item]) -> str:
    return "\n".join(f"- {i.title}" for i in items)


def _buttons(routine: Routine, still: list[Item], day: date) -> list[Button]:
    ticks = [
        Button(
            f"✓ {i.title}"[:40],
            "routine_item",
            {"routine": routine.id, "item": i.id, "day": day.isoformat()},
        )
        for i in still
    ]
    skip = Button(
        "Skip today", "routine_item", {"routine": routine.id, "skip": 1, "day": day.isoformat()}
    )
    return [*ticks, skip]


# ----- chat ---------------------------------------------------------------------------------


def _routines(ctx: ToolContext) -> Routines:
    if ctx.services.maybe(keys.routines) is None:
        raise ToolFailed("Routines aren't set up.")
    return ctx.services.get(keys.routines)


def _time(text: str, what: str) -> time:
    try:
        return time.fromisoformat(text.strip())
    except ValueError as exc:
        raise ToolFailed(f"{what} is a time like 07:30.") from exc


def _days(names: list[Any]) -> tuple[int, ...]:
    days = []
    for name in names:
        match = [i for i, d in enumerate(DAY_NAMES) if d.lower().startswith(str(name).lower()[:3])]
        if not match:
            raise ToolFailed(f"{name} isn't a day of the week.")
        days.append(match[0])
    return tuple(sorted(set(days)))


ROUTINE_ARG = {"type": "string", "description": "The routine's name, e.g. 'Morning'."}


def routine_day(said: str, today: date) -> date:
    """F40a: the day show_routines was asked about: '' or 'today', 'tomorrow', a weekday
    (its next one, today for today's own name) or a date, YYYY-MM-DD."""
    text = said.strip().lower()
    if text in ("", "today", "tonight"):
        return today
    if text == "tomorrow":
        return today + timedelta(days=1)
    match = [i for i, d in enumerate(DAY_NAMES) if text[:3] and d.lower().startswith(text[:3])]
    if match:
        return today + timedelta(days=(match[0] - today.weekday()) % 7)
    from themi.standard.tasks import day_arg

    try:
        return day_arg(said.strip(), today)
    except ValueError as exc:
        raise ToolFailed(f"{said} isn't a day: say today, tomorrow, a weekday or a date.") from exc


@tool(
    "show_routines",
    "Read this person's routines kept in Themi for one day: each routine's name and window, "
    "and that day's items (which are done, today). Themi checks each one as its window "
    "ends. day: '' for today, 'tomorrow', a weekday or YYYY-MM-DD ('what's my routine "
    "tomorrow?': 'tomorrow').",
    {"day": {"type": "string"}},
)
async def show_routines(ctx: ToolContext, args: dict[str, Any]) -> str:
    routines = _routines(ctx)
    day = routine_day(str(args.get("day") or ""), routines.today(ctx.member))
    return routines.describe(ctx.member, day) + " Say it in words, as a short list."


@tool(
    "set_routine",
    "Add one of this person's routines in Themi, or change its window or name ('add a "
    "Before school routine from 7 to 8', 'my evening routine ends at 9'). starts and ends: "
    "24-hour times like 07:00; ends '' for until an hour before their quiet hours.",
    {
        "name": ROUTINE_ARG,
        "starts": {"type": "string"},
        "ends": {"type": "string"},
        "new_name": {"type": "string", "description": "A new name, or ''."},
    },
)
async def set_routine(ctx: ToolContext, args: dict[str, Any]) -> str:
    routines = _routines(ctx)
    name = " ".join(str(args["name"]).split()).removesuffix(" routine").strip()
    if not name:
        raise ToolFailed("A routine needs a name.")
    starts = _time(str(args["starts"]), "starts")
    ends = _time(str(args["ends"]), "ends") if str(args.get("ends") or "").strip() else None
    try:
        routine, new = routines.set(ctx.member, name, starts, ends, str(args.get("new_name") or ""))
    except ValueError as exc:
        raise ToolFailed(str(exc)) from exc
    verb = "Added" if new else "Changed"
    return f"{verb} the {routine.name} routine: {routines.window(routine, ctx.member)}."


@tool(
    "remove_routine",
    "Remove one of this person's routines in Themi, with its items.",
    {"name": ROUTINE_ARG},
)
async def remove_routine(ctx: ToolContext, args: dict[str, Any]) -> str:
    routines = _routines(ctx)
    routine = routines.find(ctx.member, str(args["name"]))
    if routine is None:
        raise ToolFailed(f"They have no routine called {args['name']}.")
    count = len(routines.items(routine))
    routines.remove(routine)
    return f"Removed the {routine.name} routine{f' and its {count} items' if count else ''}."


@staged_tool(
    "add_routine_item",
    "Add an item to a routine kept in Themi, theirs or someone else's ('add vitamins to my "
    "morning routine', 'put feed the birds on Eli's evening routine on weekdays'). days: day "
    "names, [] for every day. just_today: true for today only. person: '' for them. Not a chore "
    "or a list.",
    {
        "routine": ROUTINE_ARG,
        "title": {"type": "string"},
        "days": {"type": "array", "items": {"type": "string", "enum": list(DAY_NAMES)}},
        "just_today": {"type": "boolean"},
        "person": {"type": "string"},
    },
)
async def add_routine_item(ctx: ToolContext, args: dict[str, Any]) -> Proposal:
    routines = _routines(ctx)
    person = str(args.get("person") or "").strip()
    member = ctx.member
    if person:
        found = next(
            (m for m in ctx.services.store.list_members() if name_key(m.name) == name_key(person)),
            None,
        )
        if found is None:
            raise ToolFailed(f"There's nobody called {person} in the family.")
        member = found
    routine = routines.find(member, str(args["routine"]))
    if routine is None:
        raise ToolFailed(
            f"{member.name} has no routine called {args['routine']}; set_routine adds one."
        )
    title = " ".join(str(args["title"]).split())[:50]
    if not title:
        raise ToolFailed("An item needs a name.")
    if asked_to_remove(ctx.request_text):  # F33d
        already_there(title, routine.name, [i.title for i in routines.items(routine)])
    days = _days(list(args.get("days") or []))
    only_on = routines.today(member) if args.get("just_today") else None
    asked = member.id == ctx.member.id and in_their_words(ctx, title)
    when = (
        "just today"
        if only_on
        else ("every day" if not days else and_list([DAY_NAMES[d] for d in days]))
    )
    whose = "your" if member.id == ctx.member.id else f"{member.name}'s"
    return Proposal(
        ADD_CATEGORY,
        f"{title} on {whose} {routine.name} routine, {when}",
        ADD_EXECUTOR,
        {
            "member": member.id,
            "routine": routine.name,
            "title": title,
            "days": list(days),
            "only_on": only_on.isoformat() if only_on else None,
        },
        requested=asked,
    )


MISS_LISTED = 12  # items named in a miss, closest first


def _item_for(ctx: ToolContext, title: str, routine: Routine | None = None) -> tuple[Item, bool]:
    """The item they mean, and whether it was found only by a near name (F33c). None found,
    or more than one near: the miss says what's there, so the model's next round can pick
    the right one instead of looking (reply 237 took three rounds)."""
    routines = _routines(ctx)
    item = routines.find_item(ctx.member, title, routine)
    if item is not None:
        return item, False
    near = routines.near_items(ctx.member, title, routine)
    if len(near) == 1:
        return near[0], True
    each = [routine] if routine else routines.of(ctx.member)
    where = (
        f"{ctx.member.name}'s {routine.name} routine"
        if routine
        else f"{ctx.member.name}'s routines"
    )
    miss = f"No item like {title} on {where}."
    if near:
        names = ", ".join(i.title for i in near)
        raise ToolFailed(f"{miss} More than one is close: {names}. Ask which one.")
    if routine:
        items = sorted(routines.items(routine), key=lambda i: -words_in_common(title, i.title))
        listed = ", ".join(i.title for i in items[:MISS_LISTED])
        raise ToolFailed(f"{miss} It has: {listed}." if listed else f"{miss} It's empty.")
    parts = []
    for r in each:
        items = sorted(routines.items(r), key=lambda i: -words_in_common(title, i.title))
        if items:
            parts.append(f"{r.name}: {', '.join(i.title for i in items[:MISS_LISTED])}.")
    raise ToolFailed(" ".join([miss, *parts]))


item_for = _item_for  # F32b: the chore chart finds a routine item the same way


@tool(
    "remove_routine_item",
    "Remove an item from one of this person's routines in Themi. routine: '' to look in all.",
    {"title": {"type": "string"}, "routine": {"type": "string"}},
)
async def remove_routine_item(ctx: ToolContext, args: dict[str, Any]) -> Done:
    routines = _routines(ctx)
    routine = routines.find(ctx.member, str(args["routine"])) if args.get("routine") else None
    item, near = _item_for(ctx, str(args["title"]), routine)
    routines.remove_item(item)
    name = routines.get(item.routine_id).name
    said = f'Removed "{item.title}" from your {name} routine.'
    return Done(said, asked=not near and in_their_words(ctx, item.title))  # F33a, F33c


@tool(
    "tick_routine_item",
    "Tick off an item on this person's routine in Themi for today, when they say they did it "
    "('I walked the dog', 'took my vitamins').",
    {"title": {"type": "string"}},
)
async def tick_routine_item(ctx: ToolContext, args: dict[str, Any]) -> Done:
    routines = _routines(ctx)
    item, near = _item_for(ctx, str(args["title"]))
    today = routines.today(routines.owner(item))
    await routines.tick_now(item, today)
    await routines.show_tick(item, today)
    said = f'Ticked "{item.title}" for today.'
    return Done(said, asked=not near and in_their_words(ctx, item.title))  # F33a, F33c


class RoutinesModule(Module):
    """Routines: morning, evening and the rest."""

    name = "routines"
    message_kinds = (ROUTINE_MESSAGE,)
    title = "Routines"
    group = TASKS
    icon = icons.LOOP
    actions = ("routine_item_add",)
    on_shared_screens = ("routine_item_add",)  # CH4
    summary = "Morning, evening and other routines, one step at a time."
    outside = STAYS_HOME
    sample = (
        Said("add vitamins to my morning routine", me=True),
        Said("Added vitamins to your Morning routine."),
        Said("Morning routine, still open: vitamins. Done already?"),
        Said("yep", me=True),
    )
    tool_groups = (groups.ROUTINES,)

    def install(self, ctx: ModuleContext) -> None:
        routines = ctx.provide(Routines(ctx.services))
        routines.install()
        ctx.services.energy.declare_input(*THINGS_DONE)  # EM3: its checks are `done`
        ctx.services.text_group_sources.append(routines.named_groups)
        ctx.periodic("routines.check", timedelta(minutes=15), routines.check)
