"""MV1: an event moved to another calendar, from its card on the wall (the Move Events Plan).

Every calendar Themi can write to is offered (Michael, 2026-12-18): each chosen calendar
whose accessRole is owner or writer, through every enabled account in the household, and
the family calendar. Its time, place, notes and guests stay as they are.

How it moves (the plan's "How a move works"):
- within one Google account, Google's own move: the event keeps its id, invites and
  changed instances;
- to another account, a copy and a delete: the copy goes in first, and the original is
  deleted only once Google has it, so a failure never loses the event (a failed delete takes
  the copy back out). Guests are told (`sendUpdates=all`) only then;
- a repeating event: "this" (just this one) is a one-off copy and this instance cancelled;
  "following" (this one and every one after) moves the whole series when it's the first
  instance, else ends the series the day before and starts a new one from here. Instances
  cancelled or changed one by one go across as EXDATEs and one-off events.

Between Google and another service, or two of those (IN6b): also a copy, a check and a delete,
but only for an event without guests. One that repeats goes as just one date, or all of it with
its rule and the dates skipped or changed (IN9d); never "this and the ones after". The copy
carries what every service has: title, place, notes, times, and free or busy.

Google moves only events of type `default` (F102a): one Gmail added (`fromGmail`) moves as a
copy and a delete even within an account, and loses Gmail's updates; a birthday, focus time,
out-of-office time or a working location stays where it is.

What can't move is `why_not`'s: Themi's copies (F34f), events Themi keeps in step with
something else, invites someone else sent, a private event on a frame, a calendar Themi can
only read.

A move is staged under `calendar_move`; a tap is the person's own yes (requested), so it runs
at once. `calendar_moves` keeps ids, calendars, the part moved and old recurrence rules, for
Undo and the audit: never titles, notes or guests. Undo runs the move in reverse, reading
the event from Google again.

MV4, the owner's note: when Undo ends (a queued job, `NOTE_JOB`), whoever's own calendar the
event left or joined, and who didn't move it, is told in one line (the Calendar module's
`calendar` kind, low priority). Moves of one event made in each other's Undo window make one
note, from where it started to where it ended: none if it's back, or if it was undone. The
family calendar is everyone's, so nobody is told for it.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from themi import clock
from themi.accounts import Member
from themi.autonomy import ExecutionContext
from themi.calendars import (
    CAN_WRITE,
    MAIN,
    CalendarHub,
    Draft,
    EventNotFound,
    GuestsWouldHear,
    edges,
)
from themi.calendars import CalendarError as HubError
from themi.calendars.series import same
from themi.channels.outbox import Priority
from themi.core.calendar_view import COPY
from themi.core.wording import NO_TITLE
from themi.localtime import to_utc_iso
from themi_google import keys
from themi_google.connectors.gcal import CalendarError, CalendarNotFound
from themi_google.connectors.google.accounts import SERVICE

if TYPE_CHECKING:
    from themi.core.services import Services
    from themi.scheduler import Scheduler

log = logging.getLogger(__name__)

CATEGORY = "calendar_move"
EXECUTOR = "calendar_move"
UNDO_FOR = timedelta(minutes=2)  # the wall card's close (WL5a's CLOSE_AFTER)
NOTE_JOB = "calendar_moves.note"  # MV4: the owner's note, once Undo ends
NOTE_KIND = "calendar"  # the Calendar module's kind (receptivity): no new one
THEMI_MADE = "event:"  # K3: an event Themi made from chat, which may move
PARTS = ("one", "this", "following", "series")  # IN9d: "series", all of it, between services
# What a copy carries (the rest is Google's own, or the old organiser's)
CARRIED = (
    "summary", "description", "location", "start", "end", "recurrence", "reminders",
    "colorId", "transparency", "visibility", "guestsCanModify", "guestsCanInviteOthers",
    "guestsCanSeeOtherGuests", "source",
)  # fmt: skip


@dataclass(frozen=True)
class Where:
    """A calendar an event can go to, and the account it's written through."""

    calendar_id: str  # as the account reads it ("primary" for its own)
    account_id: int  # written through
    member_id: int  # whose account
    address: str  # that account's address
    name: str  # as Google names it ("primary" for someone's own)
    family: bool  # the family calendar Themi writes to (prompt 26)
    same_account: bool  # Google's own move, from where the event is now
    here: bool  # where it is now
    key: str  # which calendar it is, whoever reads it
    service: str = ""  # its service, when that isn't Google ("Outlook")
    crosses: bool = False  # IN6b: it, or where the event is now, isn't Google's
    series: bool = False  # IN9d: then, whether all of a repeating event can go there


def calendar_key(calendar_id: str, address: str) -> str:
    """Which Google calendar it is: someone's primary one is their address."""
    return address.lower() if calendar_id == MAIN and address else calendar_id


@dataclass(frozen=True)
class Details:
    """MV2: what the picker needs from Google, in one read of the event (and its series)."""

    invite: bool  # someone else sent it: only they can move it
    guests: int
    repeats: str  # "" (a one-off), "DAILY", "WEEKLY" or another of RRULE's FREQ
    kind: str = "default"  # Google's eventType: "fromGmail" moves as a copy (F102a)


@dataclass(frozen=True)
class Moved:
    """One move, as `calendar_moves` keeps it."""

    id: int
    at: datetime
    part: str
    from_account: int
    from_calendar: str
    from_event: str
    to_account: int
    to_calendar: str
    to_event: str
    by_member: int
    from_wall: str
    undone: bool


class CalendarMoves:
    def __init__(self, services: Services, jobs: Scheduler | None = None) -> None:
        self.services = services
        self.db = services.store.db
        self.jobs = jobs

    def install(self) -> None:
        self.services.provide(keys.calendar_moves, self)
        self.services.autonomy.executors.register(EXECUTOR)(self._execute)
        if self.jobs is not None:
            self.jobs.handler(NOTE_JOB)(self._note_job)

    # ----- what can move, and where ------------------------------------------------------

    def why_not(
        self,
        member_id: int,
        calendar_id: str,
        event_id: str,
        source: str | None,
        *,
        private: bool = False,
        by: Member | None = None,
    ) -> str:
        """Why an event can't move, as a word for the page to say ("copy", "kept",
        "private", "read_only"), or "" when it can. `private`: its details aren't shown on
        the wall; `by`: who's signed in, on a phone (None on a frame). The invite check
        needs Google: `invite`."""
        if source and source.startswith(COPY):
            return "copy"
        if source and not source.startswith(THEMI_MADE):
            return "kept"
        if private and (by is None or by.id != member_id):
            return "private"
        account = self._reader_account(member_id, calendar_id, event_id)
        if account is None or self._source_account(account, calendar_id) is None:
            return "read_only"
        return ""

    async def invite(self, member_id: int, calendar_id: str, event_id: str) -> bool:
        """Whether it's an invite someone else sent, so only they can move it."""
        return (await self.details(member_id, calendar_id, event_id)).invite

    async def details(self, member_id: int, calendar_id: str, event_id: str) -> Details:
        """At another service: what every service says of an event (IN6b)."""
        read_by = self._reader_account(member_id, calendar_id, event_id)
        if read_by is not None and not self._googles(read_by):
            there = await self._hub().get(read_by, calendar_id, event_id)
            return Details(not there.organizes, there.guests, "OTHER" if there.repeats else "")
        event = await self._event(member_id, calendar_id, event_id)
        organizer = event.get("organizer") or {}
        repeats = ""
        series = str(event.get("recurringEventId") or "")
        rules = list(event.get("recurrence") or [])
        if series and not rules:
            account = self._reader_account(member_id, calendar_id, event_id)
            try:
                master = await self._client(account or 0).get_event(calendar_id, series)
                rules = list(master.get("recurrence") or [])
            except CalendarError:
                rules = ["RRULE:FREQ=OTHER"]
        if series or rules:
            repeats = _rule_part(rules, "FREQ") or "OTHER"
        return Details(
            invite=bool(organizer) and not organizer.get("self", False),
            guests=_guest_count(event),
            repeats=repeats,
            kind=str(event.get("eventType") or "default"),
        )

    async def guests(self, member_id: int, calendar_id: str, event_id: str) -> int:
        return (await self.details(member_id, calendar_id, event_id)).guests

    def where_to(self, member_id: int, calendar_id: str, event_id: str) -> list[Where]:
        """Every calendar Themi can write to, once each, the one it's on now included
        (`here`). A calendar the event's own account can write to is written through it, so
        it's Google's own move."""
        reader = self.services.maybe(keys.calendars)
        if reader is None or not hasattr(reader, "writable"):
            return []
        own = self._reader_account(member_id, calendar_id, event_id)
        source = self._source_account(own, calendar_id) if own is not None else None
        family = self._family_ids()
        addresses = self._addresses()
        google = {a: self._googles(a) for a in addresses}
        crosses = source is not None and not google.get(source, True)

        def carries(account_id: int) -> bool:
            hub = self._hub()
            return source is not None and all(hub.carries_series(a) for a in (source, account_id))

        def key_of(account_id: int, calendar: str) -> str:
            """At another service an id means nothing outside its account."""
            if google.get(account_id, True):
                return calendar_key(calendar, addresses.get(account_id, ""))
            return f"{account_id}:{calendar}"

        here = key_of(own or 0, calendar_id)
        best: dict[str, Any] = {}
        for w in reader.writable():
            key = key_of(w.account_id, w.calendar_id)
            if key in best and best[key].account_id == source:
                continue
            if key not in best or w.account_id == source:
                best[key] = w
        return [
            Where(
                calendar_id=w.calendar_id,
                account_id=w.account_id,
                member_id=w.member_id,
                address=addresses.get(w.account_id, ""),
                name=w.name,
                family=w.calendar_id in family,
                same_account=w.account_id == source,
                here=key == here,
                key=key,
                service="" if google.get(w.account_id, True) else self._service(w.account_id),
                crosses=crosses or not google.get(w.account_id, True),
                series=(crosses or not google.get(w.account_id, True)) and carries(w.account_id),
            )
            for key, w in best.items()
        ]

    def _addresses(self) -> dict[int, str]:
        return {
            a.id: a.address
            for m in self.services.store.list_members()
            for a in self.services.store.linked_accounts(m.id)
        }

    # ----- moving --------------------------------------------------------------------------

    async def move(
        self,
        member_id: int,
        calendar_id: str,
        event_id: str,
        to: str,
        part: str,
        by: Member,
        *,
        title: str = "the event",
        from_wall: str = "",
    ) -> Moved | None:
        """Stage the move as `by`, requested: it runs at once. `to`: a `Where.key`. The move,
        or None when Google didn't take it (nothing changed)."""
        where = next(
            (w for w in self.where_to(member_id, calendar_id, event_id)
             if w.key == to and not w.here),
            None,
        )  # fmt: skip
        if where is None or part not in PARTS or (part == "series" and not where.series):
            return None
        payload = {
            "op": "move", "member_id": member_id, "calendar_id": calendar_id,
            "event_id": event_id, "to_calendar": where.calendar_id, "to_account": where.account_id,
            "part": part, "from_wall": from_wall,
        }  # fmt: skip
        summary = f"Move {title} to another calendar"
        outcome = await self.services.autonomy.stage(
            CATEGORY, by, summary, payload, EXECUTOR, interactive=True, requested=True
        )
        return self._by_action(outcome.action.id)

    async def undo(self, move_id: int, by: Member, *, from_wall: str = "") -> Moved | None:
        """Put a move back, while its Undo lasts: the move put back, or None when it can't
        be (too late, undone already, or Google didn't take it)."""
        moved = self.get(move_id)
        if moved is None or moved.undone or clock.now() - moved.at > UNDO_FOR:
            return None
        payload = {"op": "undo", "move_id": move_id, "from_wall": from_wall}
        outcome = await self.services.autonomy.stage(
            CATEGORY, by, "Put an event back on its calendar", payload, EXECUTOR,
            interactive=True, requested=True,
        )  # fmt: skip
        if outcome.action.status != "done":
            return None
        back = self.get(move_id)
        return back if back is not None and back.undone else None

    def get(self, move_id: int) -> Moved | None:
        row = self.db.one("SELECT * FROM calendar_moves WHERE id = ?", (move_id,))
        return _moved(row) if row is not None else None

    def _by_action(self, action_id: int) -> Moved | None:
        row = self.db.one("SELECT * FROM calendar_moves WHERE action_id = ?", (action_id,))
        return _moved(row) if row is not None else None

    async def _execute(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        """The executor. Google refusing isn't a failure to try again: the person is told at
        once, and nothing changed (no `calendar_moves` row)."""
        try:
            if payload["op"] == "undo":
                return await self._undo(int(payload["move_id"]), ctx)
            return await self._move(payload, ctx)
        except CalendarError as exc:
            log.info("A calendar move didn't go through (%s: %s)", type(exc).__name__, exc)
            if self.services.maybe(keys.calendar) is None:  # IN9c: no Google here
                return "That didn't go through, so nothing moved."
            return "Google didn't take that, so nothing moved."
        except HubError as exc:  # IN6b
            log.info("A move between services didn't go through (%s: %s)", type(exc).__name__, exc)
            return "That didn't go through, so nothing moved."

    async def _move(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        if self._by_action(ctx.action_id) is not None:  # a retry: done already
            return "Moved."
        member_id, from_cal, eid = (
            int(payload["member_id"]),
            str(payload["calendar_id"]),
            str(payload["event_id"]),
        )
        reader_account = self._reader_account(member_id, from_cal, eid)
        source = (
            self._source_account(reader_account, from_cal) if reader_account is not None else None
        )
        if source is None:
            raise CalendarError("the event's calendar can't be written to")
        to_account, to_cal, part = (
            int(payload["to_account"]),
            str(payload["to_calendar"]),
            str(payload["part"]),
        )
        if part == "series":
            new_id, _ = await self._series_across(source, from_cal, eid, to_account, to_cal)
            await self._record(payload, ctx, part, source, to_account, new_id, [], [])
            return "Moved."
        if not self._googles(source) or not self._googles(to_account):
            new_id, part = await self._across(source, from_cal, eid, to_account, to_cal, part)
            await self._record(payload, ctx, part, source, to_account, new_id, [], [])
            return "Moved."
        src, dst = self._client(source), self._client(to_account)
        event = await src.get_event(from_cal, eid)
        series_id = str(event.get("recurringEventId") or "")
        if not series_id and part != "one":
            part = "one"
        if series_id and part == "one":
            part = "this"
        old_rules: list[str] = []
        carried: list[str] = []
        if part == "one":
            new_id = await self._move_one(src, dst, source, to_account, from_cal, to_cal, event)
        elif part == "this":
            body = _copy(event, instance=True)
            made = await dst.insert_event(to_cal, body, send_updates=_updates(event, False))
            new_id = str(made["id"])
            try:
                await src.delete_event(from_cal, eid, send_updates="none")
            except CalendarError:
                await dst.delete_event(to_cal, new_id, send_updates="none")
                raise
        else:
            new_id, old_rules, carried = await self._move_following(
                src, dst, source, to_account, from_cal, to_cal, event
            )
        events = self.services.maybe(keys.events)
        mark = _mark(event)
        if events is not None and mark.startswith(THEMI_MADE) and part == "one":
            events.moved(eid, to_account, to_cal, new_id)
        await self._record(payload, ctx, part, source, to_account, new_id, old_rules, carried)
        return "Moved."

    async def _record(
        self, payload: dict[str, Any], ctx: ExecutionContext, part: str, source: int,
        to_account: int, new_id: str, old_rules: list[str], carried: list[str],
    ) -> None:  # fmt: skip
        """A move that's done, for Undo, the audit and the owner's note."""
        move_id = self.db.execute(
            "INSERT INTO calendar_moves (action_id, at, by_member, from_wall, part, from_account, "
            "from_calendar, from_event, to_account, to_calendar, to_event, old_rules, carried, "
            "whole) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                ctx.action_id, to_utc_iso(clock.now()), ctx.member.id,
                str(payload.get("from_wall") or ""),
                "following" if part == "series" else part, source,
                str(payload["calendar_id"]), str(payload["event_id"]), to_account,
                str(payload["to_calendar"]), new_id, json.dumps(old_rules) if old_rules else "",
                json.dumps(carried) if carried else "", part == "series",
            ),
        )  # fmt: skip
        if self.jobs is not None:  # MV4: the owner's note, once Undo ends
            self.jobs.enqueue(NOTE_JOB, {"move": move_id}, run_after=clock.now() + UNDO_FOR)
        await self._read_again()

    # ----- between services (IN6b) -------------------------------------------------------

    async def _across(
        self, source: int, from_cal: str, eid: str, to_account: int, to_cal: str, part: str,
        back_as: str = "",
    ) -> tuple[str, str]:  # fmt: skip
        """A move Google can't do by itself: a copy, a check that it's there, then the delete.
        Its id there, and the part moved. Only an event without guests: a copy would write to
        them again, from someone new. `back_as`: the id it had there before, for Undo."""
        hub = self._hub()
        event = await hub.get(source, from_cal, eid)
        if event.cancelled:
            raise EventNotFound("the event was deleted")
        if event.guests or not event.organizes:
            raise GuestsWouldHear("its guests would get a new invitation")
        if event.repeats and part != "this":
            raise HubError("a repeating event's later dates only move within Google")
        starts, ends = edges(event.starts, event.ends, event.all_day, self._tz())
        mark = str(event.mark or "")
        draft = Draft(
            event.title if event.title != NO_TITLE else "",
            starts,
            ends,
            place=event.place,
            notes=event.description or event.notes,
            free=event.free,
            mark=mark if mark.startswith(THEMI_MADE) else "",
            private=event.private,
        )
        # The same key each time this event goes there: one try cut short leaves no second copy
        new_id = await hub.put(
            to_account, to_cal, back_as or _move_key(source, eid, to_account, to_cal), draft
        )
        there = await hub.get(to_account, to_cal, new_id)
        if there.cancelled or (there.title, there.starts) != (event.title, event.starts):
            raise HubError("the copy isn't as the event was")
        await self._take_away(source, from_cal, eid, to_account, to_cal, new_id)
        events = self.services.maybe(keys.events)
        if events is not None and not event.repeats:
            events.moved(eid, to_account, to_cal, new_id)  # its record, when Themi made it
        return new_id, "this" if event.repeats else "one"

    async def _series_across(
        self, source: int, from_cal: str, eid: str, to_account: int, to_cal: str
    ) -> tuple[str, str]:
        """IN9d: all of a repeating event, the dates gone by too, with the ones skipped and
        changed. The id this date has there, and the series'."""
        hub = self._hub()
        event, series = (
            await hub.get(source, from_cal, eid),
            await hub.series(source, from_cal, eid),
        )
        if event.cancelled:
            raise EventNotFound("the event was deleted")
        if series.guests or not series.organizes:
            raise GuestsWouldHear("its guests would get a new invitation")
        # One put back has a new id, so it never lands on what's left of the one before
        key = _move_key(source, series.id, to_account, to_cal)
        made = await hub.put_series(to_account, to_cal, key, series)
        if not same(await hub.series(to_account, to_cal, made), series):
            await hub.remove(to_account, to_cal, made)
            raise HubError("the copy isn't as the series was")
        await self._take_away(source, from_cal, series.id, to_account, to_cal, made)
        return hub.date_id(to_account, made, event.occurs), made

    async def _take_away(
        self, source: int, from_cal: str, eid: str, to_account: int, to_cal: str, new_id: str
    ) -> None:
        """What was copied, off where it was; or the copy, when that's refused."""
        hub = self._hub()
        try:
            await hub.remove(source, from_cal, eid)
        except HubError as exc:
            # Is it still there? Only a yes takes the copy back: better two than none.
            try:
                still = not (await hub.get(source, from_cal, eid)).cancelled
            except EventNotFound:
                still = False
            if still:
                await hub.remove(to_account, to_cal, new_id)
                raise
            log.info("A moved event had gone by the time that was asked (%s)", type(exc).__name__)

    async def _move_one(
        self, src: Any, dst: Any, source: int, to_account: int, from_cal: str, to_cal: str,
        event: dict[str, Any],
    ) -> str:  # fmt: skip
        """One event, or a whole series, from its first instance's master: Google's move
        within an account, else copy then delete. Google moves only `default` events: a
        Gmail one is copied and deleted within an account too (F102a)."""
        eid = str(event["id"])
        if source == to_account and event.get("eventType", "default") == "default":
            await src.move_event(from_cal, eid, to_cal, send_updates="none")
            return eid
        body = _copy(event)
        updates = _updates(event, True)
        made = await dst.insert_event(to_cal, body, send_updates=updates)
        new_id = str(made["id"])
        try:
            await src.delete_event(from_cal, eid, send_updates=updates)
        except CalendarError:
            await dst.delete_event(to_cal, new_id, send_updates="none")
            raise
        return new_id

    async def _move_following(
        self, src: Any, dst: Any, source: int, to_account: int, from_cal: str, to_cal: str,
        event: dict[str, Any],
    ) -> tuple[str, list[str], list[str]]:  # fmt: skip
        """This instance and every one after. Returns the id this instance has now, the
        series' old rules (when it was cut short, for Undo) and the one-offs made."""
        series_id = str(event["recurringEventId"])
        stamp = str(event["id"]).rsplit("_", 1)[1]
        master = await src.get_event(from_cal, series_id)
        original = event.get("originalStartTime") or event["start"]
        first = _start_of(master["start"]) == _start_of(original)
        if first and source == to_account:
            await src.move_event(from_cal, series_id, to_cal, send_updates="none")
            return str(event["id"]), [], []
        since = _start_of(original) if not first else None
        gone, changed = await self._exceptions(src, from_cal, master, since)
        rules = list(master.get("recurrence") or [])
        old_rules = rules if not first else []
        new_rules, cut = rules, rules
        if not first:
            before = (
                await src.instances(
                    from_cal, series_id, time_max=_rfc(original, self._tz()), show_deleted=True
                )
                if _rule_part(rules, "COUNT")
                else []
            )
            new_rules = _from_here(rules, len(before))
            cut = _until_before(rules, original, len(before))
        body = _copy(master)
        if not first:
            length = _start_of(master["end"]) - _start_of(master["start"])
            body["start"] = _at(master["start"], original, timedelta(0))
            body["end"] = _at(master["end"], original, length)
        left_out = [*gone, *(c.get("originalStartTime") or c["start"] for c in changed)]
        body["recurrence"] = new_rules + _exdates(left_out)
        updates = _updates(master, source != to_account)
        made = await dst.insert_event(to_cal, body, send_updates=updates)
        new_series = str(made["id"])
        carried: list[str] = []
        try:
            for one in changed:
                got = await dst.insert_event(to_cal, _copy(one, instance=True), send_updates="none")
                carried.append(str(got["id"]))
            if first:
                await src.delete_event(from_cal, series_id, send_updates=updates)
            else:
                await src.update_event(from_cal, series_id, {**master, "recurrence": cut})
        except CalendarError:
            for made_id in (new_series, *carried):
                await dst.delete_event(to_cal, made_id, send_updates="none")
            raise
        here = next(
            (new for new, one in zip(carried, changed, strict=True)
             if _start_of(one.get("originalStartTime") or one["start"]) == _start_of(original)),
            f"{new_series}_{stamp}",
        )  # fmt: skip
        return here, old_rules, [new_series, *carried]

    async def _exceptions(
        self, client: Any, calendar_id: str, master: dict[str, Any], since: datetime | None
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """A series' instances (from `since`) cancelled, and changed, one by one."""
        items = await client.instances(
            calendar_id, str(master["id"]),
            time_min=to_utc_iso(since) if since is not None else "", show_deleted=True,
        )  # fmt: skip
        gone: list[dict[str, Any]] = []
        changed: list[dict[str, Any]] = []
        for one in items:
            original = one.get("originalStartTime") or one["start"]
            if one.get("status") == "cancelled":
                gone.append(original)
            elif _start_of(one["start"]) != _start_of(original) or any(
                one.get(k) != master.get(k) for k in ("summary", "location", "description")
            ):
                changed.append(one)
        return gone, changed

    async def _undo(self, move_id: int, ctx: ExecutionContext) -> str:
        moved = self.get(move_id)
        if moved is None or moved.undone:
            return "Put back."
        row = self.db.one("SELECT old_rules, carried FROM calendar_moves WHERE id = ?", (move_id,))
        old_rules = json.loads(row["old_rules"]) if row and row["old_rules"] else []
        carried = json.loads(row["carried"]) if row and row["carried"] else []
        if moved.part == "series":
            back_event, _ = await self._series_across(
                moved.to_account, moved.to_calendar, moved.to_event, moved.from_account,
                moved.from_calendar,
            )  # fmt: skip
            self._put_back(move_id, back_event)
            await self._read_again()
            return "Put back."
        if not self._googles(moved.from_account) or not self._googles(moved.to_account):
            back_event, _ = await self._across(
                moved.to_account, moved.to_calendar, moved.to_event, moved.from_account,
                moved.from_calendar, "one", back_as=moved.from_event,
            )  # fmt: skip
            self._put_back(move_id, back_event)
            await self._read_again()
            return "Put back."
        src, dst = self._client(moved.from_account), self._client(moved.to_account)
        back_event = moved.from_event
        if moved.part == "this":
            event = await src.get_event(moved.from_calendar, moved.from_event)
            await src.update_event(
                moved.from_calendar, moved.from_event, {**event, "status": "confirmed"}
            )
            await dst.delete_event(moved.to_calendar, moved.to_event, send_updates="none")
        elif old_rules:  # a series cut short: its old rules back, the new one gone
            series_id = moved.from_event.rsplit("_", 1)[0]
            master = await src.get_event(moved.from_calendar, series_id)
            restored = {**master, "recurrence": old_rules}
            await src.update_event(moved.from_calendar, series_id, restored)
            for made in carried:
                await dst.delete_event(moved.to_calendar, made, send_updates=_updates(master, True))
        elif moved.part == "following" and carried:  # a whole series copied across
            series = await dst.get_event(moved.to_calendar, carried[0])
            new_id = await self._back(moved, dst, src, series)
            for made in carried[1:]:
                await dst.delete_event(moved.to_calendar, made, send_updates="none")
            stamp = moved.from_event.rsplit("_", 1)[-1]
            back_event = f"{new_id}_{stamp}" if "_" in moved.from_event else new_id
        else:  # one event, or a series Google moved
            target = (
                moved.to_event.rsplit("_", 1)[0] if moved.part == "following" else moved.to_event
            )
            event = await dst.get_event(moved.to_calendar, target)
            new_id = await self._back(moved, dst, src, event)
            if moved.part == "one":
                back_event = new_id
                events = self.services.maybe(keys.events)
                if events is not None:
                    events.moved(moved.to_event, moved.from_account, moved.from_calendar, new_id)
        self._put_back(move_id, back_event)
        await self._read_again()
        return "Put back."

    def _put_back(self, move_id: int, back_event: str) -> None:
        self.db.execute(
            "UPDATE calendar_moves SET undone_at = ?, back_event = ? WHERE id = ?",
            (to_utc_iso(clock.now()), back_event, move_id),
        )

    async def _back(self, moved: Moved, dst: Any, src: Any, event: dict[str, Any]) -> str:
        """An event (or a series) moved back where it came from: its id there now."""
        return await self._move_one(
            dst, src, moved.to_account, moved.from_account, moved.to_calendar,
            moved.from_calendar, event,
        )  # fmt: skip

    # ----- plumbing --------------------------------------------------------------------------

    def _hub(self) -> CalendarHub:
        return self.services.get(keys.calendar_hub)

    def _googles(self, account_id: int) -> bool:
        """Whether it's a Google account. Between two of those, a move is Google's own way of
        doing it (`_client`), with guests and whole series."""
        found = self.db.scalar("SELECT provider FROM linked_accounts WHERE id = ?", (account_id,))
        return found is None or found == SERVICE

    def _service(self, account_id: int) -> str:
        account = self.services.store.get_linked_account(account_id)
        return self._hub().service_of(account).company

    async def _event(self, member_id: int, calendar_id: str, event_id: str) -> dict[str, Any]:
        account = self._reader_account(member_id, calendar_id, event_id)
        if account is None:
            raise CalendarNotFound(event_id)
        return await self._client(account).get_event(calendar_id, event_id)

    def _reader_account(self, member_id: int, calendar_id: str, event_id: str) -> int | None:
        reader = self.services.maybe(keys.calendars)
        if reader is None or not hasattr(reader, "account_of"):
            return None
        return reader.account_of(member_id, calendar_id, event_id)

    # ----- MV4: the owner's note --------------------------------------------------------

    async def _note_job(self, payload: dict[str, Any]) -> None:
        for member, text in await self.notes(int(payload["move"])):
            await self.services.outbox.send(
                member, text, priority=Priority.LOW, kind=NOTE_KIND,
                dedupe_key=f"{NOTE_JOB}:{payload['move']}:{member.id}",
            )  # fmt: skip

    async def notes(self, move_id: int) -> list[tuple[Member, str]]:
        """Who to tell of a move once its Undo has ended, and what: nobody when it was
        undone, when a later move of the event in its window says it instead, or when the
        event is back where it started."""
        last = self.db.one("SELECT * FROM calendar_moves WHERE id = ?", (move_id,))
        if last is None or last["undone_at"]:
            return []
        if self._next(last) is not None:
            return []  # the later move's note says where it ended
        chain = [last]
        while (before := self._before(chain[0])) is not None:
            chain.insert(0, before)
        start = chain[0]
        left = self._owner(int(start["from_account"]), str(start["from_calendar"]))
        joined = self._owner(int(last["to_account"]), str(last["to_calendar"]))
        if self._same(start, last):
            return []
        on_phones = {int(m["by_member"]) for m in chain if not m["from_wall"]}
        told = [m for m in dict.fromkeys(o for o in (left, joined) if o is not None)
                if m.id not in on_phones]  # fmt: skip
        if not told:
            return []
        title = await self._title(last)
        how = self._how(last)
        return [
            (m, f"{title} moved from {self._called(start, 'from', m)} to "
                f"{self._called(last, 'to', m)}, {how}.")
            for m in told
        ]  # fmt: skip

    def _next(self, move: Any) -> Any:
        """A move of the event from where `move` put it, within `move`'s Undo window."""
        until = to_utc_iso(datetime.fromisoformat(move["at"]) + UNDO_FOR)
        return self.db.one(
            "SELECT * FROM calendar_moves WHERE undone_at IS NULL AND id > ? "
            "AND from_calendar = ? AND from_event = ? AND at <= ? ORDER BY id LIMIT 1",
            (move["id"], move["to_calendar"], move["to_event"], until),
        )

    def _before(self, move: Any) -> Any:
        """The move that put the event where `move` took it from, when `move` came within
        its Undo window (so its own note waited for this one)."""
        found = self.db.one(
            "SELECT * FROM calendar_moves WHERE undone_at IS NULL AND id < ? "
            "AND to_calendar = ? AND to_event = ? ORDER BY id DESC LIMIT 1",
            (move["id"], move["from_calendar"], move["from_event"]),
        )
        if found is None:
            return None
        ends = datetime.fromisoformat(found["at"]) + UNDO_FOR
        return found if datetime.fromisoformat(move["at"]) <= ends else None

    def _same(self, start: Any, last: Any) -> bool:
        """Back on the calendar it started on ("primary" is each account's own)."""
        if start["from_calendar"] != last["to_calendar"]:
            return False
        if start["from_calendar"] != MAIN:
            return True
        ends = (int(start["from_account"]), int(last["to_account"]))
        if ends[0] != ends[1] and not all(self._googles(a) for a in ends):
            return False  # one person's own calendars, at two services
        return self._account_member(int(start["from_account"])) == self._account_member(
            int(last["to_account"])
        )

    def _account_member(self, account_id: int) -> int | None:
        found = self.db.scalar("SELECT member_id FROM linked_accounts WHERE id = ?", (account_id,))
        return int(found) if found is not None else None

    def _family(self, calendar_id: str) -> bool:
        """The family calendar Themi writes to, or one more than one person reads: everyone's."""
        if calendar_id in self._family_ids():
            return True
        if calendar_id == "primary":
            return False
        readers = self.db.scalar(
            "SELECT COUNT(DISTINCT a.member_id) FROM member_calendars c "
            "JOIN linked_accounts a ON a.id = c.account_id WHERE c.calendar_id = ?",
            (calendar_id,),
        )
        return int(readers or 0) > 1

    def _owner(self, account_id: int, calendar_id: str) -> Member | None:
        """Whose own calendar it is: the account's member; None for the family's."""
        if self._family(calendar_id):
            return None
        member_id = self._account_member(account_id)
        return self.services.store.get_member(member_id) if member_id is not None else None

    def _called(self, move: Any, side: str, to: Member) -> str:
        """A calendar as the note names it for `to`: "your calendar", "Erin's Work
        calendar", "the family calendar"."""
        account, calendar_id = int(move[f"{side}_account"]), str(move[f"{side}_calendar"])
        owner = self._owner(account, calendar_id)
        if owner is None:
            return "the family calendar"
        name = self.db.scalar(
            "SELECT name FROM member_calendars WHERE account_id = ? AND calendar_id = ?",
            (account, calendar_id),
        )
        address = self.db.scalar("SELECT address FROM linked_accounts WHERE id = ?", (account,))
        own = calendar_id == "primary" or not name or str(name).lower() in (
            "primary", str(address or "").lower(), calendar_id.lower()
        )  # fmt: skip
        whose = "your" if owner.id == to.id else f"{owner.name}'s"
        if own and not self._googles(account):
            return f"{whose} {self._service(account)} calendar"
        return f"{whose} calendar" if own else f"{whose} {name} calendar"

    def _how(self, move: Any) -> str:
        """Where it was moved from: "from the kitchen frame", "from Erin's phone"."""
        frame = " ".join(str(move["from_wall"] or "").split())
        if frame:
            if frame.lower() in ("wall", "the wall"):
                return "from the wall"
            named = frame if frame.lower().endswith("frame") else f"{frame} frame"
            return f"from the {named.removeprefix('the ')}"
        return f"from {self.services.store.get_member(int(move['by_member'])).name}'s phone"

    async def _title(self, move: Any) -> str:
        """The event's title, read from Google (it's never kept); "An event" without one."""
        try:
            event = await self._hub().get(
                int(move["to_account"]), str(move["to_calendar"]), str(move["to_event"])
            )
        except HubError as exc:
            log.info("Couldn't read a moved event for its note (%s)", type(exc).__name__)
            return "An event"
        return event.title if event.title != NO_TITLE else "An event"

    def _source_account(self, account_id: int, calendar_id: str) -> int | None:
        """The account to change the event's calendar through: the one it was read through
        when that can write to it, else another that can (a shared calendar)."""
        reader = self.services.maybe(keys.calendars)
        if reader is None:
            return None
        if reader.access(account_id, calendar_id) in CAN_WRITE:
            return account_id
        if calendar_id == MAIN:
            return None  # another account's "primary" is another calendar
        return next((w.account_id for w in reader.writable() if w.calendar_id == calendar_id), None)

    def _family_ids(self) -> set[str]:
        events = self.services.maybe(keys.events)
        return events.family_calendars() if events is not None else set()

    def _client(self, account_id: int) -> Any:
        sync = self.services.maybe(keys.calendar)
        if sync is None:
            raise CalendarError("Google isn't set up")
        return sync.client(account_id)

    async def _read_again(self) -> None:
        """What's kept follows at once: the calendars read again (copies and twins too)."""
        reader = self.services.maybe(keys.calendars)
        if reader is not None and hasattr(reader, "refresh"):
            await reader.refresh()

    def _tz(self) -> ZoneInfo:
        family = self.services.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")


def _moved(row: Any) -> Moved:
    return Moved(
        id=int(row["id"]),
        at=datetime.fromisoformat(row["at"]),
        part="series" if row["whole"] else str(row["part"]),
        from_account=int(row["from_account"]),
        from_calendar=str(row["from_calendar"]),
        from_event=str(row["back_event"] or row["from_event"]),
        to_account=int(row["to_account"]),
        to_calendar=str(row["to_calendar"]),
        to_event=str(row["to_event"]),
        by_member=int(row["by_member"]),
        from_wall=str(row["from_wall"]),
        undone=row["undone_at"] is not None,
    )


def _move_key(source: int, eid: str, to_account: int, to_cal: str) -> str:
    """Themi's key for an event's copy in a move between services (`event_id`'s characters)."""
    said = json.dumps([source, eid, to_account, to_cal])
    return f"themim{hashlib.sha256(said.encode()).hexdigest()[:32]}"


def _guest_count(event: dict[str, Any]) -> int:
    return sum(1 for a in event.get("attendees", []) if not a.get("self") and not a.get("resource"))


def _updates(event: dict[str, Any], across: bool) -> str:
    """Guests are told only when the event changes hands (another account)."""
    return "all" if across and _guest_count(event) else "none"


def _copy(event: dict[str, Any], *, instance: bool = False) -> dict[str, Any]:
    """What goes on the new calendar: the event's own fields and guests, without its id,
    iCalUID or Themi's markers (except K3's, which follows the event)."""
    body = {k: event[k] for k in CARRIED if k in event}
    if instance:
        body.pop("recurrence", None)
    guests = [
        {"email": a["email"], **({"optional": True} if a.get("optional") else {})}
        for a in event.get("attendees", [])
        if a.get("email") and not a.get("self")
    ]
    if guests:
        body["attendees"] = guests
    mark = _mark(event)
    if mark.startswith(THEMI_MADE):
        body["extendedProperties"] = {"private": {"themi": mark}}
    return body


def _mark(event: dict[str, Any]) -> str:
    """What Themi wrote on the event ("event:12", "copy:...", "task:3"), or ""."""
    return str(((event.get("extendedProperties") or {}).get("private") or {}).get("themi") or "")


def _start_of(value: dict[str, Any]) -> datetime:
    if "dateTime" in value:
        return datetime.fromisoformat(str(value["dateTime"]).replace("Z", "+00:00"))
    day = date.fromisoformat(str(value["date"]))
    return datetime(day.year, day.month, day.day, tzinfo=ZoneInfo("UTC"))


def _rfc(value: dict[str, Any], tz: ZoneInfo) -> str:
    if "dateTime" in value:
        return to_utc_iso(_start_of(value))
    day = date.fromisoformat(str(value["date"]))
    return to_utc_iso(datetime(day.year, day.month, day.day, tzinfo=tz))


def _at(template: dict[str, Any], original: dict[str, Any], plus: timedelta) -> dict[str, Any]:
    """A start or end like the master's (its time zone kept), at the instance's start."""
    if "date" in original:
        day = date.fromisoformat(str(original["date"])) + plus
        return {k: v for k, v in template.items() if k != "dateTime"} | {"date": day.isoformat()}
    moment = _start_of(original) + plus
    return {k: v for k, v in template.items() if k != "date"} | {"dateTime": moment.isoformat()}


def _rule_part(rules: list[str], name: str) -> str:
    for line in rules:
        if line.startswith("RRULE:"):
            for part in line[6:].split(";"):
                key, _, value = part.partition("=")
                if key == name:
                    return value
    return ""


def _with_rule(rules: list[str], drop: tuple[str, ...], add: dict[str, str]) -> list[str]:
    out: list[str] = []
    for line in rules:
        if line.startswith("RRULE:"):
            parts = [p for p in line[6:].split(";") if p.partition("=")[0] not in drop]
            parts += [f"{k}={v}" for k, v in add.items()]
            line = "RRULE:" + ";".join(parts)
        out.append(line)
    return out


def _from_here(rules: list[str], before: int) -> list[str]:
    """The new series' rules, from the instance moved: a COUNT less what came before."""
    count = _rule_part(rules, "COUNT")
    if count:
        return _with_rule(rules, ("COUNT",), {"COUNT": str(max(1, int(count) - before))})
    return rules


def _until_before(rules: list[str], original: dict[str, Any], before: int) -> list[str]:
    """The old series' rules, ending just before the instance moved."""
    if _rule_part(rules, "COUNT"):
        return _with_rule(rules, ("COUNT",), {"COUNT": str(max(1, before))})
    if "date" in original:
        last = date.fromisoformat(str(original["date"])) - timedelta(days=1)
        until = last.strftime("%Y%m%d")
    else:
        until = (
            (_start_of(original) - timedelta(seconds=1))
            .astimezone(ZoneInfo("UTC"))
            .strftime("%Y%m%dT%H%M%SZ")
        )
    return _with_rule(rules, ("UNTIL", "COUNT"), {"UNTIL": until})


DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _exdates(starts: list[dict[str, Any]]) -> list[str]:
    """EXDATE lines for instances that don't come across as they were."""
    lines: list[str] = []
    for value in starts:
        if "date" in value and DATE_ONLY.match(str(value["date"])):
            lines.append(f"EXDATE;VALUE=DATE:{str(value['date']).replace('-', '')}")
        else:
            at = _start_of(value).astimezone(ZoneInfo("UTC")).strftime("%Y%m%dT%H%M%SZ")
            lines.append(f"EXDATE:{at}")
    return lines
