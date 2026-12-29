"""A calendar moved to another account (IN15; the integrations audit, "Moving from one service
to another"). `themi.accounts.moving` starts, finishes and takes back the move; this copies the
coming events and keeps Themi's records with them.

- Every coming event on a calendar of their own is copied: the main one to the new account's main
  one, any other to one of the same name (made, where that can be). Left where they are: what has
  guests or was organized by someone else (a copy would invite people again), what a service keeps
  by itself (birthdays), and a repeating one where a service can't take it. A calendar that
  belongs to someone else isn't copied at all.
- `calendar_carried` has a row for each, written before its copy, and the copy's key comes from
  the row's: stopped anywhere, the next run carries on and makes nothing twice.
- Both are read until they finish. The old one of a pair isn't shown (`CalendarHub.hidden`). An
  event changed on the old calendar meanwhile changes its copy, unless the copy was changed too.
- Going back brings what was changed or made on the new calendar, and takes the copies off it.
- Finished, the copied events come off the old calendar only when they say so, with Undo for a day.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.accounts import LinkedAccount, Member
from themi.accounts.moving import AccountMoves, Move
from themi.autonomy import ExecutionContext, Outcome
from themi.calendars.event import Change, Draft, Event, edges, occurrence
from themi.calendars.household import HouseholdCalendar
from themi.calendars.hub import CalendarHub
from themi.calendars.series import Series, same
from themi.calendars.service import (
    MAIN,
    AccessLost,
    CalendarError,
    EventNotFound,
    NotAnswering,
)
from themi.core import keys
from themi.core.wording import NO_TITLE
from themi.localtime import to_utc_iso

if TYPE_CHECKING:
    from themi.core.services import Services
    from themi.scheduler import Scheduler

log = logging.getLogger(__name__)

CATEGORY = "calendar_carry"
EXECUTOR = "calendar_carry"
JOB = "calendars.carry"
AHEAD = timedelta(days=2 * 365)  # a date further off waits: a repeating one is copied whole
UNDO_FOR = timedelta(days=1)
SOON = timedelta(minutes=5)  # to try again, when a service didn't answer
TRIES = 3
AT_ONCE = 25  # events in one run, so other work gets its turn


@dataclass(frozen=True)
class Coming:
    """One coming event of the old account's, or all of a repeating one."""

    calendar_id: str
    source: str
    event: Event  # its soonest date
    why: str  # "" when it can be copied


@dataclass(frozen=True)
class Look:
    """What a move would do, for the page before it."""

    copied: int
    left: int
    staying: list[str]  # calendars of someone else's, by name
    household: bool  # the household's calendar is there too


@dataclass(frozen=True)
class Status:
    copied: int
    waiting: int
    failed: list[dict[str, Any]]
    left: list[dict[str, Any]]
    leaving: int  # to come off the old calendar
    off: int
    undo: bool  # what came off can still be put back

    @property
    def total(self) -> int:
        return self.copied + self.waiting + len(self.failed)


@dataclass(frozen=True)
class _Source:
    id: str
    name: str
    kind: str  # "main" | "own" | "household"


class CalendarCarry:
    use = "calendar"
    name = "calendars"
    title = "Coming events"

    def __init__(self, services: Services, jobs: Scheduler | None = None) -> None:
        self.services = services
        self.store = services.store
        self.db = services.store.db
        self.jobs = jobs
        self.hub: CalendarHub = services.get(keys.calendar_hub)
        self.household: HouseholdCalendar = services.get(keys.household_calendar)
        self.moves: AccountMoves = services.get(keys.account_moves)
        # Told at the end that a calendar's events are on another now: (old account, its
        # calendar, new account, its calendar, an event's id there from its old one)
        self.calendar_followers: list[
            Callable[[int, str, int, str, Callable[[str], str | None]], None]
        ] = []
        self._one_at_a_time = asyncio.Lock()
        self._again = False  # an old calendar couldn't be read: try again soon

    def install(self) -> None:
        self.services.provide(keys.calendar_carry, self)
        self.services.autonomy.executors.register(EXECUTOR)(self._execute)
        self.moves.can_move(self.use, self, to=self._takes)
        self.moves.holds.append(self._holds)
        if self.jobs is not None:
            self.jobs.handler(JOB)(self._job)

    def _takes(self, account: LinkedAccount) -> bool:
        return account.provider in self.hub.services and self.hub.writes(account.id)

    # ----- what's there ------------------------------

    async def look(self, old: LinkedAccount, new: LinkedAccount) -> Look:
        """Raises a `CalendarError` when the old account's calendar can't be read now."""
        sources, staying = await self._sources(old)
        found = await self._coming(old, new, sources)
        left = sum(bool(c.why) for c in found)
        return Look(len(found) - left, left, staying, self._household_on(old))

    def _household_on(self, old: LinkedAccount) -> bool:
        """The household's calendar is at this account, or was until the move started."""
        for move in self.moves.of(old.id, "going"):
            if move.use == self.use:
                return bool(self._started(move)["household"])
        there = self.household.account()
        return there is not None and there.id == old.id

    def _started(self, move: Move) -> dict[str, Any]:
        made = move.carried(self)
        return made[0] if made else {"household": False, "was": None, "chosen": []}

    async def _sources(self, old: LinkedAccount) -> tuple[list[_Source], list[str]]:
        """The calendars to copy, and the names of those that aren't theirs."""
        reader = self.services.maybe(keys.calendars)
        chosen = reader.calendars(old.id) if reader is not None else [(MAIN, MAIN)]
        listed = {c.id: c for c in await self.hub.open(old).calendars()}
        shared = self.household.known_at(old.id) if self._household_on(old) else None
        sources: list[_Source] = []
        staying: list[str] = []
        for calendar_id, name in chosen:
            there = listed.get(calendar_id)
            if calendar_id == shared:
                continue
            if calendar_id == MAIN or (there is not None and there.main):
                sources.append(_Source(calendar_id, name, "main"))
            elif there is not None and there.access == "owner":
                sources.append(_Source(calendar_id, there.name, "own"))
            else:
                staying.append(there.name if there is not None else name)
        if shared is not None:
            sources.append(_Source(shared, "", "household"))
        return sources, staying

    async def _coming(
        self, old: LinkedAccount, new: LinkedAccount, sources: list[_Source]
    ) -> list[Coming]:
        now, theirs = clock.now(), self.hub.open(old)
        series = self.hub.carries_series(old.id) and self.hub.carries_series(new.id)
        out: list[Coming] = []
        for calendar in sources:
            groups: dict[str, list[Event]] = {}
            for e in await theirs.read(calendar.id, now, now + AHEAD):
                if not (e.declined or e.cancelled or e.ends <= now or self.hub.came_back(e)):
                    groups.setdefault(e.uid or self.hub.kept_id(old, e.id), []).append(e)
            for source, dates in groups.items():
                why = ""
                if any(e.fixed for e in dates):
                    why = "fixed"
                elif any(e.guests or not e.organizes for e in dates):
                    why = "guests"
                elif any(e.repeats for e in dates) and not series:
                    why = "repeats"
                soonest = min(dates, key=lambda e: e.starts)
                out.append(Coming(calendar.id, source, soonest, why))
        return out

    def status(self, account_id: int) -> Status:
        rows = self.db.query(
            "SELECT * FROM calendar_carried WHERE old_account = ? AND state != 'returning' "
            "ORDER BY starts_at, id",
            (account_id,),
        )
        by: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            by.setdefault(row["state"], []).append(row)
        off = by.get("off", [])
        since = to_utc_iso(clock.now() - UNDO_FOR)
        return Status(
            copied=len(by.get("copied", [])) + len(by.get("dropped", [])),
            waiting=len(by.get("waiting", [])),
            failed=by.get("failed", []),
            left=by.get("left", []),
            leaving=len(by.get("leaving", [])),
            off=len(off),
            undo=any(r["changed_at"] > since for r in off),
        )

    # ----- the person's presses ------------------------------

    async def start(
        self, member: Member, old: LinkedAccount, new: LinkedAccount, uses: list[str]
    ) -> Outcome:
        return await self._ask(
            member, f"Move {old.address} to {new.address}",
            {"op": "start", "old": old.id, "new": new.id, "uses": uses},
        )  # fmt: skip

    async def take_off(self, member: Member, old: LinkedAccount) -> Outcome:
        """What was copied, off the old calendar."""
        return await self._ask(
            member, f"Take the copied events off {old.address}", {"op": "take_off", "old": old.id}
        )

    async def put_back_on(self, member: Member, old: LinkedAccount) -> Outcome:
        return await self._ask(
            member, f"Put the events back on {old.address}", {"op": "put_back_on", "old": old.id}
        )

    async def _ask(self, member: Member, summary: str, payload: dict[str, Any]) -> Outcome:
        return await self.services.autonomy.stage(
            CATEGORY, member, summary, payload, EXECUTOR, interactive=True, requested=True
        )

    async def _execute(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        old = self.store.get_linked_account(int(payload["old"]))
        if payload["op"] == "start":
            new = self.store.get_linked_account(int(payload["new"]))
            self.moves.start(ctx.member, old, new, payload["uses"])
            return f"Moving {old.address} to {new.address}."
        if old.member_id != ctx.member.id:
            raise PermissionError("that account is someone else's")
        if payload["op"] == "take_off":
            self._mark_all(old.id, "copied", "leaving")
            said = "They're coming off."
        else:
            self._mark_all(old.id, "leaving", "copied")
            self._mark_all(old.id, "off", "restoring")
            said = "They're going back."
        self.soon()
        return said

    def leave(self, old: LinkedAccount) -> None:
        """They'd rather keep the copied events on the old calendar as well."""
        self._mark_all(old.id, "copied", "stays")
        self._settled(old.id)

    def try_again(self, old: LinkedAccount) -> None:
        self.db.execute(
            "UPDATE calendar_carried SET state = 'waiting', tries = 0 "
            "WHERE old_account = ? AND state = 'failed'",
            (old.id,),
        )
        self.soon()

    def _mark_all(self, old: int, was: str, state: str) -> None:
        self.db.execute(
            "UPDATE calendar_carried SET state = ?, tries = 0, changed_at = ? "
            "WHERE old_account = ? AND state = ?",
            (state, to_utc_iso(clock.now()), old, was),
        )

    def _holds(self, account: LinkedAccount) -> bool:
        """A finished move's old account isn't retired until it's settled what happens to the
        events that were copied: a retired one can't be written to."""
        return bool(
            self.db.one(
                "SELECT 1 FROM calendar_carried WHERE old_account = ? "
                "AND state IN ('copied', 'leaving', 'restoring', 'off')",
                (account.id,),
            )
        )

    def _settled(self, old: int) -> None:
        """What was copied from it is decided: nothing keeps it from being retired."""
        account = self.store.get_linked_account(old)
        if not self._holds(account):
            self.db.execute("UPDATE calendar_carried SET title = '' WHERE old_account = ?", (old,))
            self.moves.retire_unused(self.store.get_member(account.member_id), account)

    # ----- a `Carrier` of the move ------------------------------

    def count(self, account: LinkedAccount) -> int:
        return 0  # the page asks `look`

    def carry(self, old: LinkedAccount, new: LinkedAccount, since: datetime | None) -> list[Any]:
        """At the start: the household's calendar and new events go to the new account, and the
        copying begins. At the end: what follows a whole calendar goes with it."""
        if since is not None:
            self._calendars_follow(old, new)
            self.household.leave(old.id)
            return []
        self.db.execute(  # from an earlier move between these two
            "DELETE FROM calendar_carried WHERE old_account IN (?, ?) AND new_account IN (?, ?) "
            "AND state NOT IN ('undoing', 'returning')",
            (old.id, new.id, old.id, new.id),
        )
        there = self._household_on(old)
        was, name = self.household.settings()
        if there:
            self.household.choose(new.id, name)
        self.soon()
        return [{"household": there, "was": was, "chosen": self._chosen(new.id)}]

    def put_back(self, move: Move, old: LinkedAccount, new: LinkedAccount) -> None:
        """At once: Themi's records and new events are the old calendar's again. Then, in the
        background, the copies come off the new one."""
        begun = self._started(move)
        shared = self.household.known_at(new.id)
        if begun["household"]:
            home = self.household.known_at(old.id)
            self.household.choose(begun["was"], self.household.settings()[1])
        else:
            home = None
        reader = self.services.maybe(keys.calendars)
        if reader is not None:
            reader.choose(new.id, [(str(c), str(n)) for c, n in begun["chosen"]])
        self.db.execute(
            "DELETE FROM calendar_carried WHERE old_account = ? AND new_account = ? "
            "AND state IN ('waiting', 'left', 'failed')",
            (old.id, new.id),
        )
        rows = self._rows("old_account = ? AND new_account = ? AND state IN ('copied', 'dropped')",
                          old.id, new.id)  # fmt: skip
        for row in rows:
            self.hub.follow(row["new_event"], old.id, row["old_calendar"], row["old_event"])
            self._set(row["id"], state="undoing", tries=0)
        for made in self.hub.made_since(new.id, move.started_at):
            if made["what_for"].startswith("copy:"):  # remade where the household's calendar is
                self._add_row(new.id, made["calendar_id"], made["event_id"], made["uid"],
                              old.id, "", "undone")  # fmt: skip
                continue
            to = home if home is not None and made["calendar_id"] == shared else MAIN
            self._add_row(new.id, made["calendar_id"], made["event_id"], made["uid"], old.id, to,
                          "returning")  # fmt: skip
        self.soon()

    def _add_row(
        self, account: int, calendar: str, event: str, uid: str, to: int, to_calendar: str,
        state: str,
    ) -> None:  # fmt: skip
        now = to_utc_iso(clock.now())
        self.db.execute(
            "INSERT OR IGNORE INTO calendar_carried (old_account, old_calendar, source, old_event, "
            "old_uid, new_account, new_calendar, starts_at, state, changed_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (account, calendar, event, event, uid, to, to_calendar, now, state, now),
        )

    def _calendars_follow(self, old: LinkedAccount, new: LinkedAccount) -> None:
        def there(event_id: str) -> str | None:
            entry = self.db.one(
                "SELECT uid, occurs FROM calendar_entries WHERE account_id = ? AND event_id = ?",
                (old.id, event_id),
            )
            return self.hub.copy_of(old.id, entry["uid"], entry["occurs"]) if entry else None

        self.hub.copies_follow(there)
        for row in self.db.query(
            "SELECT DISTINCT old_calendar, new_calendar FROM calendar_carried "
            "WHERE old_account = ? AND new_account = ? AND new_calendar != ''",
            (old.id, new.id),
        ):
            for told in self.calendar_followers:
                told(old.id, row["old_calendar"], new.id, row["new_calendar"], there)

    # ----- the work ------------------------------

    def soon(self, wait: timedelta = timedelta(0)) -> None:
        if self.jobs is not None and (
            not wait or not any(j["kind"] == JOB for j in self.jobs.jobs("queued"))
        ):
            self.jobs.enqueue(JOB, run_after=clock.now() + wait)

    async def _job(self, _: dict[str, Any]) -> None:
        await self.run()

    async def run(self) -> int:
        """Every move there is, as far as it can go now. Returns how many events were seen to.
        Also a periodic job: what changed on an old calendar while both are read."""
        async with self._one_at_a_time:
            done, self._again = 0, False
            for row in self.db.query(
                "SELECT old_id FROM account_moves WHERE state = 'going' AND use = ?", (self.use,)
            ):
                done += await self._going(row["old_id"])
            done += await self._each("undoing", self._undo)
            done += await self._each("undone", self._only_remove)
            done += await self._each("returning", self._return)
            done += await self._each("leaving", self._take_off)
            done += await self._each("restoring", self._restore)
            before = to_utc_iso(clock.now() - UNDO_FOR)
            for row in self.db.query(
                "SELECT old_account, MAX(changed_at) AS at FROM calendar_carried "
                "WHERE state = 'off' GROUP BY old_account"
            ):
                if row["at"] <= before:  # Undo is over
                    self._mark_all(row["old_account"], "off", "stays")
                    self._settled(row["old_account"])
            if self._again or self.db.one(
                "SELECT 1 FROM calendar_carried WHERE state IN "
                "('waiting', 'undoing', 'undone', 'returning', 'leaving', 'restoring')"
            ):
                self.soon(timedelta(seconds=1) if done else SOON)
            reader = self.services.maybe(keys.calendars)
            if done and reader is not None:
                await reader.refresh()
            return done

    async def _going(self, old_id: int) -> int:
        move = next(m for m in self.moves.of(old_id, "going") if m.use == self.use)
        old, new = (self.store.get_linked_account(i) for i in (move.old_id, move.new_id))
        if not old.enabled or not new.enabled:
            return 0
        try:
            done = await self._list(old, new)
        except CalendarError as exc:
            log.info("A calendar being moved couldn't be read (%s)", type(exc).__name__)
            self._again = True
            return 0
        done += await self._each("waiting", self._copy, old.id)
        return done

    async def _list(self, old: LinkedAccount, new: LinkedAccount) -> int:
        """What's coming on the old calendar: a row for each that's new, and what changed about
        the ones that were copied. Returns how many copies changed."""
        sources, _ = await self._sources(old)
        found = await self._coming(old, new, sources)
        rows = {
            (r["old_calendar"], r["source"]): r
            for r in self._rows("old_account = ? AND new_account = ?", old.id, new.id)
        }
        fresh = [c for c in found if (c.calendar_id, c.source) not in rows]
        if fresh:
            places = await self._places(old, new, sources)
            now = to_utc_iso(clock.now())
            for c in fresh:
                self.db.execute(
                    "INSERT INTO calendar_carried (old_account, old_calendar, source, old_event, "
                    "old_uid, new_account, new_calendar, repeats, title, starts_at, state, why, "
                    "seen, changed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (old.id, c.calendar_id, c.source, self.hub.kept_id(old, c.event.id),
                     c.event.uid, new.id, places[c.calendar_id], int(c.event.repeats),
                     c.event.title, to_utc_iso(c.event.starts), "left" if c.why else "waiting",
                     c.why, _seen(c.event), now),
                )  # fmt: skip
        for c in found:
            row = rows.get((c.calendar_id, c.source))
            if row is not None and row["state"] in ("left", "failed", "waiting"):
                state = ("left" if c.why else
                         "waiting" if row["state"] == "left" else row["state"])  # fmt: skip
                self._set(row["id"], state=state, why=c.why, title=c.event.title)
        changed = 0
        seen = {(c.calendar_id, c.source): _seen(c.event) for c in found}
        for key, row in rows.items():
            # One date says enough of an event to tell; a repeating one is read whole
            if row["state"] == "copied" and (row["repeats"] or seen.get(key) != row["seen"]):
                changed += await self._follow_changes(row)
                self._set(row["id"], seen=seen.get(key, ""))
        gone = {k for k in rows if k not in {(c.calendar_id, c.source) for c in found}}
        for key in gone:
            if rows[key]["state"] in ("left", "failed", "waiting"):  # over, or deleted there
                self.db.execute("DELETE FROM calendar_carried WHERE id = ?", (rows[key]["id"],))
        return changed

    async def _places(
        self, old: LinkedAccount, new: LinkedAccount, sources: list[_Source]
    ) -> dict[str, str]:
        """Where each calendar's events go on the new account, whose calendars Themi reads
        from now on."""
        places = {
            r["old_calendar"]: r["new_calendar"]
            for r in self._rows("old_account = ? AND new_account = ?", old.id, new.id)
        }
        if all(s.id in places for s in sources):
            return places
        theirs = self.hub.open(new)
        listed = await theirs.calendars()
        reader = self.services.maybe(keys.calendars)
        read = dict(self._chosen(new.id))
        main = next(((c.id, c.name) for c in listed if c.main), (MAIN, MAIN))
        more: dict[str, str] = {}
        for source in sources:
            if source.id in places:
                continue
            if source.kind == "household":
                target = await self.household.target()
                places[source.id] = target.calendar_id
                more[target.calendar_id] = self.household.settings()[1]
                continue
            if source.kind == "own":
                name = source.name.strip()
                there = next(
                    (c.id for c in listed
                     if c.name.strip().lower() == name.lower() and c.writable and not c.main),
                    None,
                )  # fmt: skip
                if there is None and self.hub.service_of(new).can.make_calendar:
                    try:
                        there = await theirs.make_calendar(name)
                    except NotAnswering:
                        raise
                    except CalendarError:  # its main one will do
                        log.info("The new account wouldn't make a calendar")
                if there is not None:
                    places[source.id] = there
                    more[there] = name
                    continue
            places[source.id] = MAIN
        if reader is not None and (more or read) and (set(more) | {main[0]}) - set(read):
            # Once any is chosen, the main one has to be too
            reader.choose(new.id, list(({main[0]: main[1]} | read | more).items()))
        if reader is not None and (more or read):  # so it's read by its own id, not as "primary"
            places = {k: main[0] if v == MAIN else v for k, v in places.items()}
            self.db.execute(
                "UPDATE calendar_carried SET new_calendar = ? "
                "WHERE old_account = ? AND new_account = ? AND new_calendar = ?",
                (main[0], old.id, new.id, MAIN),
            )
        return places

    def _chosen(self, account_id: int) -> list[tuple[str, str]]:
        return [
            (r["calendar_id"], r["name"])
            for r in self.db.query(
                "SELECT calendar_id, name FROM member_calendars WHERE account_id = ?",
                (account_id,),
            )
        ]

    async def _each(self, state: str, do: Callable[[Any], Any], old: int | None = None) -> int:
        """Each row in that state, those that failed before last. A service that doesn't answer
        three times running is left for later."""
        rows = self._rows(
            "state = ? AND (? IS NULL OR old_account = ?) ORDER BY tries, starts_at, id LIMIT ?",
            state, old, old, AT_ONCE,
        )  # fmt: skip
        done = silent = 0
        for row in rows:
            try:
                await do(row)
            except AccessLost:
                break
            except CalendarError as exc:
                log.info("Event %s of a move: %s (%s)", row["id"], state, type(exc).__name__)
                again = isinstance(exc, NotAnswering)
                if again and row["tries"] + 1 < TRIES:
                    self._set(row["id"], tries=row["tries"] + 1)
                elif state == "waiting":
                    self._set(row["id"], state="failed")
                elif state in ("leaving", "restoring"):  # it stays as it is
                    self._set(row["id"], state="stays")
                else:  # going back: it stays on both
                    self.db.execute("DELETE FROM calendar_carried WHERE id = ?", (row["id"],))
                silent = silent + 1 if again else 0
                if silent >= TRIES:
                    break
            else:
                done, silent = done + 1, 0
        for account in {r["old_account"] for r in rows if state in ("leaving", "restoring")}:
            self._settled(account)
        return done

    async def _copy(self, row: dict[str, Any]) -> None:
        old, there = row["old_account"], (row["old_calendar"], row["old_event"])
        try:
            thing = await self._read(old, *there, bool(row["repeats"]))
        except EventNotFound:
            self.db.execute("DELETE FROM calendar_carried WHERE id = ?", (row["id"],))
            return
        if thing.guests:
            self._set(row["id"], state="left", why="guests")
            return
        new_id = await self._write(row, _key(row), thing)
        copy = await self._read(row["new_account"], row["new_calendar"], new_id, thing.whole)
        if not copy.like(thing):
            await self.hub.remove(row["new_account"], row["new_calendar"], new_id)
            raise CalendarError("the copy isn't as the event was")
        with self.db.transaction():
            self._set(
                row["id"], state="copied", old_event=thing.id, new_event=new_id, new_uid=copy.uid,
                old_said=thing.said(), new_said=copy.said(), tries=0,
            )  # fmt: skip
            self.hub.follow(thing.id, row["new_account"], row["new_calendar"], new_id)

    async def _write(self, row: dict[str, Any], key: str, thing: _Thing) -> str:
        """`thing` on the new calendar, under Themi's key for it. Its id there."""
        account, calendar = row["new_account"], row["new_calendar"]
        if isinstance(thing.what, Series):
            return await self.hub.put_series(account, calendar, key, thing.what)
        return await self.hub.put(account, calendar, key, thing.what)

    async def _follow_changes(self, row: dict[str, Any]) -> int:
        """An event changed or deleted on the old calendar since: so is its copy, when nobody
        changed that one."""
        old = await self._maybe(row, "old")
        if old is not None and old.said() == row["old_said"]:
            return 0
        new = await self._maybe(row, "new")
        if new is None:
            self._set(row["id"], state="dropped")
            return 0
        if new.said() != row["new_said"] or new.guests or (old is not None and old.guests):
            if old is not None:
                self._set(row["id"], old_said=old.said())
            return 0
        if old is None:
            if datetime.fromisoformat(row["starts_at"]) > clock.now():
                await self.hub.remove(row["new_account"], row["new_calendar"], row["new_event"])
                self.db.execute("DELETE FROM calendar_carried WHERE id = ?", (row["id"],))
            return 1
        await self._write(row, _key(row), old)
        after = await self._read(
            row["new_account"], row["new_calendar"], row["new_event"], old.whole
        )
        self._set(row["id"], old_said=old.said(), new_said=after.said(), title=old.title)
        return 1

    # ----- going back ------------------------------

    async def _undo(self, row: dict[str, Any]) -> None:
        new, old = await self._maybe(row, "new"), await self._maybe(row, "old")
        alone = old is not None and old.said() == row["old_said"] and not old.guests
        if new is None:  # they took it off the new one meanwhile, so it's off the old one too
            if alone:
                await self.hub.remove(row["old_account"], row["old_calendar"], row["old_event"])
        elif not new.guests:  # with guests it has a life of its own there
            if new.said() != row["new_said"] and alone:
                await self._change(row["old_account"], row["old_calendar"], row["old_event"], new)
            await self.hub.remove(row["new_account"], row["new_calendar"], row["new_event"])
        self.db.execute("DELETE FROM calendar_carried WHERE id = ?", (row["id"],))

    async def _change(self, account: int, calendar: str, event_id: str, to: _Thing) -> None:
        if isinstance(to.what, Series):
            key = self.hub.id_there(self.store.get_linked_account(account), event_id)
            await self.hub.put_series(account, calendar, key.removesuffix(".ics"), to.what)
            return
        what = to.what
        change = Change(what.title, what.place, (what.starts, what.ends), what.notes)
        await self.hub.change(account, calendar, event_id, lambda _: change)

    async def _only_remove(self, row: dict[str, Any]) -> None:
        await self.hub.remove(row["old_account"], row["old_calendar"], row["old_event"])
        self.db.execute("DELETE FROM calendar_carried WHERE id = ?", (row["id"],))

    async def _return(self, row: dict[str, Any]) -> None:
        """An event Themi made on the new calendar while they were moving: to the old one."""
        try:
            thing = await self._read(row["old_account"], row["old_calendar"], row["old_event"],
                                     False)  # fmt: skip
        except EventNotFound:
            self.db.execute("DELETE FROM calendar_carried WHERE id = ?", (row["id"],))
            return
        if not thing.guests:
            made = await self._write(row, _key(row), thing)
            self.hub.follow(row["old_event"], row["new_account"], row["new_calendar"], made)
            await self.hub.remove(row["old_account"], row["old_calendar"], row["old_event"])
        self.db.execute("DELETE FROM calendar_carried WHERE id = ?", (row["id"],))

    # ----- off the old calendar ------------------------------

    async def _take_off(self, row: dict[str, Any]) -> None:
        old = await self._maybe(row, "old")
        if old is not None and (old.guests or old.said() != row["old_said"]):
            self._set(row["id"], state="stays")  # someone changed it there since: it's not a copy
            return
        if old is not None:
            await self.hub.remove(row["old_account"], row["old_calendar"], row["old_event"])
        self._set(row["id"], state="off", changed_at=to_utc_iso(clock.now()))

    async def _restore(self, row: dict[str, Any]) -> None:
        new = await self._maybe(row, "new")
        if new is None or new.guests:
            self._set(row["id"], state="stays")
            return
        account, calendar = row["old_account"], row["old_calendar"]
        if isinstance(new.what, Series):
            await self._change(account, calendar, row["old_event"], new)
            back = row["old_event"]
        else:
            back = await self.hub.put(account, calendar, row["old_event"], new.what)
        again = await self._read(account, calendar, back, new.whole)
        self._set(row["id"], state="copied", old_event=back, old_said=again.said(),
                  old_uid=again.uid)  # fmt: skip

    # ----- plumbing ------------------------------

    async def _read(self, account: int, calendar: str, event_id: str, whole: bool) -> _Thing:
        """An event as it is now, or all of a repeating one."""
        event = await self.hub.get(account, calendar, event_id)
        if event.cancelled:
            raise EventNotFound("the event was deleted")
        if whole or event.repeats:
            series = await self.hub.series(account, calendar, event_id)
            guests = bool(series.guests or not series.organizes)
            return _Thing(series.id, event.uid, series, guests)
        starts, ends = edges(event.starts, event.ends, event.all_day, self.hub.tz())
        draft = Draft(
            event.title if event.title != NO_TITLE else "", starts, ends, place=event.place,
            notes=event.description or event.notes, free=event.free, mark=str(event.mark or ""),
            private=event.private,
        )  # fmt: skip
        return _Thing(event_id, event.uid, draft, bool(event.guests or not event.organizes))

    async def _maybe(self, row: dict[str, Any], side: str) -> _Thing | None:
        """The old or the new one of a pair; None once it's deleted."""
        try:
            return await self._read(row[f"{side}_account"], row[f"{side}_calendar"],
                                    row[f"{side}_event"], bool(row["repeats"]))  # fmt: skip
        except EventNotFound:
            return None

    def _rows(self, where: str, *args: Any) -> list[dict[str, Any]]:
        return self.db.query(f"SELECT * FROM calendar_carried WHERE {where}", args)

    def _set(self, row_id: int, **values: Any) -> None:
        named = ", ".join(f"{name} = ?" for name in values)
        self.db.execute(
            f"UPDATE calendar_carried SET {named} WHERE id = ?", (*values.values(), row_id)
        )


@dataclass(frozen=True)
class _Thing:
    """An event to copy, or a whole series."""

    id: str  # as kept
    uid: str
    what: Draft | Series
    guests: bool  # someone else is on it, or it's someone else's

    @property
    def whole(self) -> bool:
        return isinstance(self.what, Series)

    @property
    def title(self) -> str:
        return (self.what.first if isinstance(self.what, Series) else self.what).title or NO_TITLE

    def like(self, other: _Thing) -> bool:
        if isinstance(self.what, Series) and isinstance(other.what, Series):
            return same(self.what, other.what)
        if isinstance(self.what, Series) or isinstance(other.what, Series):
            return False
        return _plain(self.what)[:3] == _plain(other.what)[:3]

    def said(self) -> str:
        """To tell whether it was changed since."""
        what = self.what
        if isinstance(what, Series):
            told: Any = [
                _plain(what.first), str(what.zone), sorted(what.rule.upper().split(";")),
                sorted(occurrence(w) for w in what.extra),
                sorted(occurrence(w) for w in what.skipped),
                sorted([occurrence(c.occurs), _plain(c.event)] for c in what.changed),
            ]  # fmt: skip
        else:
            told = _plain(what)
        return hashlib.sha256(json.dumps(told).encode()).hexdigest()[:24]


def _plain(event: Draft) -> list[Any]:
    return [
        " ".join(event.title.split()), occurrence(event.starts), occurrence(event.ends),
        " ".join(event.place.split()), " ".join(event.notes.split()), event.free, event.private,
    ]  # fmt: skip


def _seen(event: Event) -> str:
    told = [event.title, to_utc_iso(event.starts), to_utc_iso(event.ends), event.place,
            event.notes, event.free, event.private, event.guests]  # fmt: skip
    return hashlib.sha256(json.dumps(told).encode()).hexdigest()[:24]


def _key(row: dict[str, Any]) -> str:
    """Themi's key for the copy (`household.event_id`'s characters): the same however many times
    it's tried, and not one an earlier move used."""
    said = json.dumps([row["id"], row["source"], row["old_account"], row["new_account"],
                       row["changed_at"]])  # fmt: skip
    return f"themic{hashlib.sha256(said.encode()).hexdigest()[:32]}"
