"""Each person's own calendars: busy blocks (S2) and, since K1, what's on them.

Every 15 minutes, for each linked account Themi reads calendars from, through the hub
(`hub.py`), whichever service it's at, the calendars the
person chose (the primary one if they haven't) are read for the next two weeks, and
the week before from its start (F19a, bug #105: "what happened yesterday?" had no
events, and the morning's were gone from today).
What's kept, per event: its title, place, start and end, whether it's all day and
whether it's a video call (a link and no real place, F103c), and which of Themi's own
events it is. Never attendees.
Since WL7 its description is kept too, as plain text cut to `MAX_NOTES`, for the
wall's Event view; it never reaches the model (`context` and `event_line` leave it
out), since what others write into an invitation is the riskiest text there is.
Cancelled events and invitations the person declined are left out.

- Busy blocks: timed events that aren't shown as free. Themi's blocks of time for
  a task (K5, `TASK_BLOCK`) aren't busy time, or they'd hold back that task's own
  nudge. A timed event from one local midnight to another (a holiday with times, F42a) is
  an all-day event, not busy time. The blocks hold Themi's messages (like busy times) and
  feed the Shadow Calendar.
- Details: the next two days reach the model as data from outside, in a delimited
  block, only in conversations the owner's setting allows ("calendar_details":
  just them, their partners, or people they picked).

A person can switch the "calendar" input off; their blocks and events are then
deleted and nothing more is read. If Google can't be reached, the last read is kept.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from themi import clock
from themi.accounts import AccountStore, LinkedAccount, Member
from themi.calendars.event import MAX_TEXT, Event
from themi.calendars.hub import CalendarHub, Copy, on_calendar, seconds
from themi.calendars.service import CAN_WRITE, MAIN, AccessLost, Calendars
from themi.core.calendar_view import (  # CR10b1: the shapes everyone shares
    MAX_WORDS,
    CalendarPreferences,
    Entry,
    event_line,
    sees_details,
)
from themi.core.prompts import as_data
from themi.localtime import to_utc_iso

log = logging.getLogger(__name__)

LOOK_AHEAD = timedelta(days=14)
LOOK_BACK = timedelta(days=7)  # from midnight: today's earlier events, and the week before
CONTEXT_DAYS = 2  # today and tomorrow, for the model
LIVE_KEEP = timedelta(minutes=5)  # F59f: a range read for the wall's calendar, kept this long
HEAVY_DAY = timedelta(hours=4)  # EM6: a heavy day, for the energy model's modifiers


@dataclass(frozen=True)
class Writable:
    """MV1: a calendar Themi can write to, through one linked account."""

    account_id: int
    member_id: int  # whose account it's written through
    calendar_id: str
    name: str  # as Google names it ("primary" for someone's own)


@dataclass(frozen=True)
class CalendarRead:
    """F109c: one account's calendars, all read: the ids of the events each one has between
    `since` and `until`. An event that isn't among them has moved, or is gone."""

    account_id: int
    since: datetime
    until: datetime
    ids: dict[str, set[str]]


class CalendarReader:
    def __init__(
        self,
        store: AccountStore,
        hub: CalendarHub,
        lost: Callable[[LinkedAccount], Awaitable[None]] | None = None,
    ) -> None:
        self.store = store
        self.db = store.db
        self.hub = hub
        self.lost = lost  # IN7: told of an account whose sign-in is refused
        # F34e: told after a person's calendars are read (the same event twice, F34f's copies)
        self.listeners: list[Callable[[Member], Awaitable[object]]] = []
        # F109c: told what an account's calendars held, once all of them are read
        self.read_listeners: list[Callable[[CalendarRead], Awaitable[object]]] = []
        # F59f: ranges read straight from the service (the wall's month), by person and range
        self._live: dict[tuple[int, str, str], tuple[datetime, list[Entry]]] = {}

    def has_calendars(self) -> bool:
        """Whether there's a calendar to speak of here: a service people link accounts at, or
        one someone has added by its link (IN10a), which needs no service set up."""
        return any(s.can.write for s in self.hub.services.values()) or any(
            self.hub.reads(a)
            for m in self.store.list_members()
            for a in self.store.linked_accounts(m.id)
        )

    def forget_ranges(self) -> None:
        """F65e (bug #277): ranges read straight from the service are read again next time (an
        event Themi added, moved or deleted, or a calendar read that changed things)."""
        self._live.clear()

    def stored(self, start: datetime, end: datetime) -> bool:
        """F59f: whether [start, end) is inside what the regular read keeps (last week to two
        weeks ahead), so `entries` has it."""
        tz = self._tz()
        local = clock.now().astimezone(tz)
        since = datetime(local.year, local.month, local.day, tzinfo=tz) - LOOK_BACK
        return start >= since and end <= clock.now() + LOOK_AHEAD

    async def entries_between(self, member: Member, start: datetime, end: datetime) -> list[Entry]:
        """F59f (idea #258): a person's events in [start, end), read from the service when it's
        outside what's kept, and held for LIVE_KEEP so moving about the wall's month doesn't
        ask it each tap. Nothing is stored."""
        if self.stored(start, end) or not member.tracks("calendar"):
            return self.entries(member, start, end)
        key = (member.id, to_utc_iso(start), to_utc_iso(end))
        now = clock.now()
        held = self._live.get(key)
        if held is not None and now - held[0] < LIVE_KEEP:
            return held[1]
        words = self._words(member)
        read: list[tuple[LinkedAccount, str, Event]] = []
        for account in self.store.linked_accounts(member.id):
            if not self.hub.reads(account):
                continue
            theirs = self.hub.open(account)
            try:
                for calendar_id, _ in self.calendars(account.id):
                    read += [
                        (account, calendar_id, e)
                        for e in await theirs.read(calendar_id, start, end)
                        if on_calendar(e) and not self.hub.came_back(e)
                    ]
            except Exception as exc:  # what's kept still shows
                log.warning("Couldn't read a range for account %s (%s)", account.id,
                            type(exc).__name__)  # fmt: skip
                continue
        hidden, marks = self.hub.hidden(), self.hub.copied_from()  # IN15
        moving = {i for i, (account, _, e) in enumerate(read) if (account.id, e.uid) in hidden}
        left_out = moving | seconds(
            self._copy(i, e.uid, e.occurs, account, calendar_id)
            for i, (account, calendar_id, e) in enumerate(read)
            if i not in moving
        )
        rows = [
            Entry(
                member.id,
                e.title,
                e.place,
                e.starts,
                e.ends,
                e.all_day,
                e.call,
                marks.get(self.hub.kept_id(account, e.id), e.mark),
                calendar_id,
                self.hub.kept_id(account, e.id),
                e.notes,
                words.get((account.id, calendar_id), ""),
                plans=self.hub.plans(account),
            )
            for i, (account, calendar_id, e) in enumerate(read)
            if i not in left_out
        ]
        own = {f"copy:{self.hub.kept_id(account, e.id)}" for account, _, e in read}
        rows = sorted(
            (r for r in rows if r.source not in own),
            key=lambda r: (r.starts_at, not r.all_day),
        )
        self._live = {k: v for k, v in self._live.items() if now - v[0] < LIVE_KEEP}
        self._live[key] = (now, rows)
        return rows

    # ----- reading them ------------------------------------------------------------------

    async def refresh(self, only: Member | None = None) -> int:
        """Scheduler job: re-read everyone's last week and next two (or one person's: F34d,
        an event they've just added). Returns how many accounts were read."""
        read = 0
        now = clock.now()
        tz = self._tz()
        local = now.astimezone(tz)
        since = datetime(local.year, local.month, local.day, tzinfo=tz) - LOOK_BACK
        done: list[Member] = []
        for member in self.store.list_members():
            if only is not None and member.id != only.id:
                continue
            if not member.tracks("calendar"):
                self.db.execute("DELETE FROM calendar_busy WHERE member_id = ?", (member.id,))
                self.db.execute("DELETE FROM calendar_entries WHERE member_id = ?", (member.id,))
                continue
            for account in self.store.linked_accounts(member.id):
                if account.uses.get("calendar") is False:  # IN7: switched off, as above
                    self.db.execute(
                        "DELETE FROM calendar_entries WHERE account_id = ?", (account.id,)
                    )
                if not self.hub.reads(account):
                    continue
                theirs = self.hub.open(account)
                found: list[tuple[str, Event]] = []
                ids: dict[str, set[str]] = {}
                await self._learn_access(account.id, theirs)
                try:
                    for calendar_id, _ in self.calendars(account.id):
                        events = await theirs.read(calendar_id, since, now + LOOK_AHEAD)
                        found += [
                            (calendar_id, e)
                            for e in events
                            if on_calendar(e) and not self.hub.came_back(e)
                        ]
                        ids[calendar_id] = {self.hub.kept_id(account, e.id) for e in events}
                except Exception as exc:  # keep what we knew; try again next time
                    log.warning(
                        "Couldn't read the calendar for account %s (%s)",
                        account.id,
                        type(exc).__name__,
                    )
                    await self._failed(account, exc)
                    continue
                self.store.account_synced(account.id, now, "calendar")
                self._keep(member, account, found, now)
                for told in self.read_listeners:
                    try:
                        await told(CalendarRead(account.id, since, now + LOOK_AHEAD, ids))
                    except Exception:
                        log.exception("A calendar read listener failed for %s", account.id)
                read += 1
                done.append(member)
            self._settle(member)
        if done:
            self.forget_ranges()  # F65e
        for member in {m.id: m for m in done}.values():
            for listener in self.listeners:
                try:
                    await listener(member)
                except Exception:
                    log.exception("A calendar listener failed for member %s", member.id)
        return read

    async def _failed(self, account: LinkedAccount, exc: Exception) -> None:
        """IN7: what Accounts says about it. A refused app password is over for all of the
        account; a sign-in at Google is only when Google said so of the sign-in itself, which
        has switched the account off by now, and not of its calendars alone."""
        refused = account.kind == "password" or not (
            self.store.get_linked_account(account.id).enabled
        )
        if isinstance(exc, AccessLost) and refused and self.lost is not None:
            await self.lost(account)
        else:
            self.store.account_sync_failed(account.id, clock.now(), "calendar")

    def _keep(
        self, member: Member, account: LinkedAccount, found: list[tuple[str, Event]], now: datetime
    ) -> None:
        stamp = to_utc_iso(now)
        plans, marks = self.hub.plans(account), self.hub.copied_from()
        with self.db.transaction():
            self.db.execute("DELETE FROM calendar_entries WHERE account_id = ?", (account.id,))
            self.db.execute(
                "INSERT INTO calendar_reads (account_id, member_id, read_at) VALUES (?, ?, ?) "
                "ON CONFLICT(account_id) DO UPDATE SET read_at = excluded.read_at",
                (account.id, member.id, stamp),
            )
            for calendar_id, e in found:
                kept = self.hub.kept_id(account, e.id)
                self.db.execute(
                    "INSERT INTO calendar_entries (member_id, account_id, calendar_id, event_id, "
                    "title, location, starts_at, ends_at, all_day, video, busy, source, "
                    "fetched_at, guests, recurring, notes, uid, occurs, private) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        member.id, account.id, calendar_id, kept,
                        e.title, e.place, to_utc_iso(e.starts), to_utc_iso(e.ends),
                        int(e.all_day), int(e.call), int(e.busy and plans),
                        marks.get(kept, e.mark), stamp, e.guests, int(e.repeats),
                        e.notes, e.uid, e.occurs, int(e.private),
                    ),
                )  # fmt: skip

    def _settle(self, member: Member) -> None:
        """Over all a person's accounts, once they're read: which entries are the same event as
        another service's, and their busy time, with such an event counted once."""
        accounts = {a.id: a for a in self.store.linked_accounts(member.id)}
        with self.db.transaction():
            self.db.execute(
                "UPDATE calendar_entries SET second = 0 WHERE member_id = ? AND second = 1",
                (member.id,),
            )
            rows = self.db.query(
                "SELECT id, uid, occurs, account_id, calendar_id FROM calendar_entries "
                "WHERE member_id = ? AND uid != ''",
                (member.id,),
            )
            hidden = self.hub.hidden()  # IN15
            moving = {r["id"] for r in rows if (r["account_id"], r["uid"]) in hidden}
            left_out = moving | seconds(
                self._copy(
                    r["id"], r["uid"], r["occurs"], accounts[r["account_id"]], r["calendar_id"]
                )
                for r in rows
                if r["account_id"] in accounts and r["id"] not in moving
            )
            for entry_id in left_out:
                self.db.execute("UPDATE calendar_entries SET second = 1 WHERE id = ?", (entry_id,))
            self.db.execute("DELETE FROM calendar_busy WHERE member_id = ?", (member.id,))
            self.db.execute(
                "INSERT INTO calendar_busy (member_id, account_id, starts_at, ends_at, "
                "fetched_at) SELECT member_id, account_id, starts_at, ends_at, fetched_at "
                "FROM calendar_entries WHERE member_id = ? AND busy = 1 AND second = 0 "
                "ORDER BY id",
                (member.id,),
            )

    def _copy(
        self, key: int, uid: str, occurs: str, account: LinkedAccount, calendar_id: str
    ) -> Copy:
        return Copy(
            key,
            uid,
            occurs,
            account.provider,
            self.access(account.id, calendar_id) in CAN_WRITE,
            calendar_id == MAIN,
            account.id,
        )

    # ----- which calendars ----------------------------------------------------------------

    async def _learn_access(self, account_id: int, theirs: Calendars) -> None:
        """MV1: whether Themi can write to each chosen calendar, from the calendar list, once
        (a calendar chosen since has none yet)."""
        unknown = self.db.scalar(
            "SELECT 1 FROM member_calendars WHERE account_id = ? AND access_role = ''",
            (account_id,),
        )
        if unknown is None:
            return
        try:
            listed = await theirs.calendars()
        except Exception as exc:  # next read tries again
            log.info("Couldn't list calendars for account %s (%s)", account_id,
                     type(exc).__name__)  # fmt: skip
            return
        for c in listed:
            ids = {c.id} | ({MAIN} if c.main else set())
            for calendar_id in ids:
                self.db.execute(
                    "UPDATE member_calendars SET access_role = ? "
                    "WHERE account_id = ? AND calendar_id = ?",
                    (c.access, account_id, calendar_id),
                )

    def access(self, account_id: int, calendar_id: str) -> str:
        """MV1: how far Themi may go on one of the calendars read through an account: its
        primary one and the family calendar Themi writes to are "owner"; '' when not known."""
        row = self.db.one(
            "SELECT access_role FROM member_calendars WHERE account_id = ? AND calendar_id = ?",
            (account_id, calendar_id),
        )
        if row is not None and row["access_role"]:
            return str(row["access_role"])
        family = self.db.scalar(
            "SELECT 1 FROM calendars WHERE account_id = ? AND calendar_id = ?",
            (account_id, calendar_id),
        )
        if family is not None:
            return "owner"
        if row is None and calendar_id == MAIN:
            return "owner" if self.hub.writes(account_id) else "reader"
        return ""

    def writable(self) -> list[Writable]:
        """MV1: every calendar Themi can write to, through each enabled account of everyone
        whose calendar it reads, and the family calendar. One calendar reached through two
        accounts is listed twice: a move picks the account."""
        out: list[Writable] = []
        for member in self.store.list_members():
            if not member.tracks("calendar"):
                continue
            for account in self.store.linked_accounts(member.id):
                if not self.hub.reads(account):
                    continue
                for calendar_id, name in self.calendars(account.id):
                    if self.access(account.id, calendar_id) in CAN_WRITE:
                        out.append(Writable(account.id, member.id, calendar_id, name))
        seen = {(w.account_id, w.calendar_id) for w in out}
        for row in self.db.query(
            "SELECT c.account_id, c.calendar_id, c.name, a.member_id FROM calendars c "
            "JOIN linked_accounts a ON a.id = c.account_id WHERE a.retired_at IS NULL"
        ):
            if (row["account_id"], row["calendar_id"]) not in seen:
                out.append(Writable(int(row["account_id"]), int(row["member_id"]),
                                    str(row["calendar_id"]), str(row["name"])))  # fmt: skip
        return out

    def account_of(self, member_id: int, calendar_id: str, event_id: str) -> int | None:
        """MV1: the account an event of someone's was read through; for one further out than
        what's kept (F59f's month), their account that reads its calendar."""
        found = self.db.scalar(
            "SELECT account_id FROM calendar_entries "
            "WHERE member_id = ? AND calendar_id = ? AND event_id = ?",
            (member_id, calendar_id, event_id),
        )
        if found is not None:
            return int(found)
        for account in self.store.linked_accounts(member_id):
            if self.hub.reads(account) and calendar_id in {
                c for c, _ in self.calendars(account.id)
            }:
                return account.id
        return None

    def calendars(self, account_id: int) -> list[tuple[str, str]]:
        """(id, name) of the calendars read for an account: the chosen ones, else primary."""
        rows = self.db.query(
            "SELECT calendar_id, name FROM member_calendars WHERE account_id = ? ORDER BY name",
            (account_id,),
        )
        return [(r["calendar_id"], r["name"]) for r in rows] or [(MAIN, MAIN)]

    def choose(self, account_id: int, chosen: list[tuple[str, str]]) -> None:
        """The calendars to read for an account; none chosen means the primary one."""
        with self.db.transaction():
            self.db.execute("DELETE FROM member_calendars WHERE account_id = ?", (account_id,))
            for calendar_id, name in chosen:
                self.db.execute(
                    "INSERT INTO member_calendars (account_id, calendar_id, name) VALUES (?, ?, ?)",
                    (account_id, calendar_id, name[:MAX_TEXT]),
                )

    def untitled_words(self, member: Member) -> dict[str, str]:
        """What they call the events with no title, by calendar id."""
        return self.store.preferences(member.id, CalendarPreferences).untitled_words()

    def name_untitled(self, member: Member, names: dict[str, str]) -> None:
        """What to call the events with no title on these calendars of theirs, wherever Themi
        shows them; blank goes back to "(no title)". Nothing is written to any calendar."""
        kept = self.untitled_words(member)
        for calendar_id, name in names.items():
            kept[calendar_id] = " ".join(name.replace("|", " ").split())[:MAX_WORDS].strip()
        lines = tuple(f"{c} | {words}" for c, words in sorted(kept.items()) if words)
        self.store.save_preferences(member, member.id, CalendarPreferences, no_title=lines)
        self.forget_ranges()

    def _words(self, member: Member) -> dict[tuple[int, str], str]:
        """`untitled_words` by account and calendar as the reads know it: Google's id for a
        main calendar is its account's address, and a read may say just "primary"."""
        words = self.untitled_words(member)
        if not words:
            return {}
        found = {}
        for account in self.store.linked_accounts(member.id):
            found |= {(account.id, calendar): said for calendar, said in words.items()}
            if said := words.get(account.address):
                found[(account.id, MAIN)] = said
        return found

    # ----- for the rest of Themi ----------------------------------------------------------

    def blocks(
        self, member: Member, start: datetime, end: datetime
    ) -> list[tuple[datetime, datetime]]:
        """Busy blocks overlapping [start, end), soonest first."""
        if not member.tracks("calendar"):
            return []
        rows = self.db.query(
            "SELECT starts_at, ends_at FROM calendar_busy WHERE member_id = ? "
            "AND ends_at > ? AND starts_at < ? ORDER BY starts_at",
            (member.id, to_utc_iso(start), to_utc_iso(end)),
        )
        return [
            (datetime.fromisoformat(r["starts_at"]), datetime.fromisoformat(r["ends_at"]))
            for r in rows
        ]

    def heavy_day_before(self, member: Member, day: date) -> bool:
        """EM6's condition: four hours or more of busy time the day before `day`."""
        tz = self._tz()
        eve = day - timedelta(days=1)
        start = datetime(eve.year, eve.month, eve.day, tzinfo=tz)
        end = datetime(day.year, day.month, day.day, tzinfo=tz)
        busy = sum(
            (
                (min(e, end) - max(s, start)).total_seconds()
                for s, e in self.blocks(member, start, end)
            ),
            0.0,
        )
        return busy >= HEAVY_DAY.total_seconds()

    def entries(self, member: Member, start: datetime, end: datetime) -> list[Entry]:
        """A person's events overlapping [start, end), soonest first."""
        if not member.tracks("calendar"):
            return []
        rows = self.db.query(
            "SELECT * FROM calendar_entries WHERE member_id = ? AND ends_at > ? AND starts_at < ? "
            "ORDER BY starts_at, all_day DESC, id",
            (member.id, to_utc_iso(start), to_utc_iso(end)),
        )
        own = {f"copy:{r['event_id']}" for r in rows}
        # F34f: a copy of their own event on the family calendar is the same event
        rows = [r for r in rows if not r["second"] and r["source"] not in own]
        copies = self.hub.copies()  # IN15: one of someone else's that's on another calendar now
        rows = [
            {**r, "calendar_id": c["new_calendar"], "event_id": self.hub.date_of(c, r["occurs"])}
            if (c := copies.get(r["uid"])) and c["old_account"] != r["account_id"]
            and c["new_account"] != r["account_id"] else r
            for r in rows
        ]  # fmt: skip
        words = self._words(member)
        to_see = {a.id for a in self.store.linked_accounts(member.id) if not self.hub.plans(a)}
        return [
            Entry(
                r["member_id"],
                r["title"],
                r["location"],
                datetime.fromisoformat(r["starts_at"]),
                datetime.fromisoformat(r["ends_at"]),
                bool(r["all_day"]),
                bool(r["video"]),
                r["source"],
                r["calendar_id"],
                r["event_id"],
                r["notes"],
                words.get((r["account_id"], r["calendar_id"]), ""),
                plans=r["account_id"] not in to_see,
            )
            for r in rows
        ]

    def visible_to(self, viewer: Member) -> list[Member]:
        """Whose event details this person may see: their own, and those of whoever shares
        theirs with them (HH4)."""
        return [m for m in self.store.list_members() if sees_details(self.store, viewer, m)]

    def context(self, viewer: Member) -> str:
        """Today's and tomorrow's events for the model, as data from outside ("" if none)."""
        tz = self._tz()
        today = clock.now().astimezone(tz).date()
        start = datetime(today.year, today.month, today.day, tzinfo=tz)
        end = start + timedelta(days=CONTEXT_DAYS)
        read = [(o, e) for o in self.visible_to(viewer) for e in self.entries(o, start, end)]
        originals = {e.event_id for _, e in read if e.event_id}
        lines, seen = [], set()
        for owner, e in read:
            if e.copy_of in originals:
                continue  # F34f: a copy, with the event itself here too
            if not e.event_id or (e.calendar_id, e.event_id) not in seen:  # bug #43
                seen.add((e.calendar_id, e.event_id))
                lines.append(f"{owner.name} · {event_line(e, tz)}")
        return as_data("calendars", "\n".join(lines)) if lines else ""

    def _tz(self) -> ZoneInfo:
        return self.hub.tz()
