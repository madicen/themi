"""Each person's own calendars: busy blocks (S2) and, since K1, what's on them.

Every 15 minutes, for each linked account with calendar access, the calendars the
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
  just them, or their partner too).

A person can switch the "calendar" input off; their blocks and events are then
deleted and nothing more is read. If Google can't be reached, the last read is kept.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from html import unescape
from typing import Any
from zoneinfo import ZoneInfo

from themi import clock
from themi.accounts import AccountStore, Member
from themi.core.calendar_view import (  # CR10b1: the shapes everyone shares
    MAX_WORDS,
    CalendarPreferences,
    Entry,
    event_line,
)
from themi.core.prompts import as_data
from themi.core.wording import NO_TITLE
from themi.localtime import to_utc_iso
from themi_google.connectors.gcal.sync import CalendarSync
from themi_google.connectors.google import CALENDAR_SCOPE

log = logging.getLogger(__name__)

LOOK_AHEAD = timedelta(days=14)
LOOK_BACK = timedelta(days=7)  # from midnight: today's earlier events, and the week before
CONTEXT_DAYS = 2  # today and tomorrow, for the model
LIVE_KEEP = timedelta(minutes=5)  # F59f: a range read for the wall's calendar, kept this long
# F103c: a "place" that only says the event is a call.
CALL_NAME = re.compile(
    r"(?:(?:on|via)\s+)?(?:zoom|google\s+meet|(?:microsoft|ms)\s+teams|teams|skype|webex|"
    r"facetime|online|virtual)(?:\s+(?:meeting|call|video\s+call))?\W*",
    re.I,
)
TASK_BLOCK = "task-block:"  # K5: time Themi blocked for a task; never busy
MAX_TEXT = 200
MAX_NOTES = 600  # WL7: an event's notes, kept for the wall (which shortens them again)
BREAK = re.compile(r"<br\s*/?>|</p>|</div>|</li>", re.I)
TAG = re.compile(r"<[^>]+>")
VIDEO = re.compile(r"https?://\S*(?:zoom\.us|meet\.google\.com|teams\.microsoft\.com)", re.I)


def _when(value: dict[str, Any], tz: ZoneInfo) -> tuple[datetime, bool] | None:
    if "dateTime" in value:
        return datetime.fromisoformat(value["dateTime"].replace("Z", "+00:00")), False
    if "date" in value:
        day = date.fromisoformat(value["date"])
        return datetime(day.year, day.month, day.day, tzinfo=tz), True
    return None


def _whole_days(begins: datetime, ends: datetime, tz: ZoneInfo) -> bool:
    """F42a (bug #201): a timed event from one local midnight to a later one covers whole
    days, as a holiday or a day off written with times does. It's an all-day event: not busy
    time, and said as all day."""
    first, last = begins.astimezone(tz), ends.astimezone(tz)
    return first.time() == last.time() == time(0) and last.date() > first.date()


def _is_call(event: dict[str, Any], location: str) -> bool:
    """Whether it's a video call. F103c (bug #359): Google adds a Meet link by itself to an
    event with guests, so one with a real place is somewhere to go, link or not."""
    if VIDEO.search(location) or CALL_NAME.fullmatch(location):
        return True
    return not location and bool(event.get("hangoutLink") or event.get("conferenceData"))


def _notes(description: str) -> str:
    """WL7: an event's description as plain text. Google keeps it as light HTML; links
    keep their words, tags go, and the lines stay lines."""
    text = unescape(TAG.sub("", BREAK.sub("\n", description)))
    lines = (" ".join(line.split()) for line in text.splitlines())
    return "\n".join(line for line in lines if line)[:MAX_NOTES]


def _entry(event: dict[str, Any], tz: ZoneInfo) -> dict[str, Any] | None:
    """What's kept of an event, or None if it's not on the person's calendar any more."""
    if event.get("status") == "cancelled":
        return None
    for attendee in event.get("attendees", []):
        if attendee.get("self") and attendee.get("responseStatus") == "declined":
            return None
    begins, ends = _when(event.get("start", {}), tz), _when(event.get("end", {}), tz)
    if begins is None or ends is None or ends[0] <= begins[0]:
        return None
    location = " ".join(str(event.get("location") or "").split())[:MAX_TEXT]
    source = (event.get("extendedProperties") or {}).get("private", {}).get("themi")
    all_day = begins[1] or _whole_days(begins[0], ends[0], tz)
    return {
        "event_id": str(event.get("id", "")),
        "title": " ".join(str(event.get("summary") or NO_TITLE).split())[:MAX_TEXT],
        "location": location,
        "starts_at": begins[0],
        "ends_at": ends[0],
        "all_day": all_day,
        "video": _is_call(event, location),
        "busy": not all_day
        and event.get("transparency") != "transparent"
        and not str(source or "").startswith(TASK_BLOCK),
        "source": str(source) if source else None,
        # F34e: other people on it (a meeting), and whether it's one of a series.
        "guests": sum(
            1 for a in event.get("attendees", []) if not a.get("self") and not a.get("resource")
        ),
        "recurring": bool(event.get("recurringEventId") or event.get("recurrence")),
        "notes": _notes(str(event.get("description") or "")),
    }


HEAVY_DAY = timedelta(hours=4)  # EM6: a heavy day, for the energy model's modifiers
CAN_WRITE = ("owner", "writer")  # MV1: Google's accessRole for a calendar Themi can write to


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


class CalendarBusy:
    def __init__(self, store: AccountStore, sync: CalendarSync) -> None:
        self.store = store
        self.db = store.db
        self.sync = sync
        # F34e: told after a person's calendars are read (the same event twice, F34f's copies)
        self.listeners: list[Callable[[Member], Awaitable[object]]] = []
        # F109c: told what an account's calendars held, once all of them are read
        self.read_listeners: list[Callable[[CalendarRead], Awaitable[object]]] = []
        # F59f: ranges read straight from Google (the wall's month), by person and range
        self._live: dict[tuple[int, str, str], tuple[datetime, list[Entry]]] = {}

    def forget_ranges(self) -> None:
        """F65e (bug #277): ranges read straight from Google are read again next time (an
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
        """F59f (idea #258): a person's events in [start, end), read from Google when it's
        outside what's kept, and held for LIVE_KEEP so moving about the wall's month doesn't
        call Google each tap. Nothing is stored."""
        if self.stored(start, end) or not member.tracks("calendar"):
            return self.entries(member, start, end)
        key = (member.id, to_utc_iso(start), to_utc_iso(end))
        now = clock.now()
        held = self._live.get(key)
        if held is not None and now - held[0] < LIVE_KEEP:
            return held[1]
        tz = self._tz()
        words = self._words(member)
        rows: list[Entry] = []
        for account in self.store.linked_accounts(member.id):
            if not account.enabled or not account.allows(CALENDAR_SCOPE):
                continue
            client = self.sync.client(account.id)
            try:
                for calendar_id, _ in self.calendars(account.id):
                    for event in await client.list_events(
                        calendar_id, to_utc_iso(start), to_utc_iso(end)
                    ):
                        if (e := _entry(event, tz)) is not None:
                            rows.append(
                                Entry(
                                    member.id,
                                    e["title"],
                                    e["location"],
                                    e["starts_at"],
                                    e["ends_at"],
                                    e["all_day"],
                                    e["video"],
                                    e["source"],
                                    calendar_id,
                                    e["event_id"],
                                    e["notes"],
                                    words.get((account.id, calendar_id), ""),
                                )
                            )
            except Exception as exc:  # what's kept still shows
                log.warning("Couldn't read a range for account %s (%s)", account.id,
                            type(exc).__name__)  # fmt: skip
                continue
        own = {f"copy:{r.event_id}" for r in rows}
        rows = sorted(
            (r for r in rows if r.source not in own),
            key=lambda r: (r.starts_at, not r.all_day),
        )
        self._live = {k: v for k, v in self._live.items() if now - v[0] < LIVE_KEEP}
        self._live[key] = (now, rows)
        return rows

    # ----- reading Google ---------------------------------------------------------------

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
                if not account.enabled or not account.allows(CALENDAR_SCOPE):
                    continue
                client = self.sync.client(account.id)
                found: list[tuple[str, dict[str, Any]]] = []
                ids: dict[str, set[str]] = {}
                await self._learn_access(account.id, client)
                try:
                    for calendar_id, _ in self.calendars(account.id):
                        events = await client.list_events(
                            calendar_id, to_utc_iso(since), to_utc_iso(now + LOOK_AHEAD)
                        )
                        found += [(calendar_id, e) for ev in events if (e := _entry(ev, tz))]
                        ids[calendar_id] = {
                            str(ev.get("id")) for ev in events if ev.get("status") != "cancelled"
                        }
                except Exception as exc:  # keep what we knew; try again next time
                    log.warning(
                        "Couldn't read the calendar for account %s (%s)",
                        account.id,
                        type(exc).__name__,
                    )
                    continue
                self._keep(member, account.id, found, now)
                for told in self.read_listeners:
                    try:
                        await told(CalendarRead(account.id, since, now + LOOK_AHEAD, ids))
                    except Exception:
                        log.exception("A calendar read listener failed for %s", account.id)
                read += 1
                done.append(member)
        if done:
            self.forget_ranges()  # F65e
        for member in {m.id: m for m in done}.values():
            for listener in self.listeners:
                try:
                    await listener(member)
                except Exception:
                    log.exception("A calendar listener failed for member %s", member.id)
        return read

    def _keep(
        self,
        member: Member,
        account_id: int,
        found: list[tuple[str, dict[str, Any]]],
        now: datetime,
    ) -> None:
        stamp = to_utc_iso(now)
        with self.db.transaction():
            self.db.execute("DELETE FROM calendar_busy WHERE account_id = ?", (account_id,))
            self.db.execute("DELETE FROM calendar_entries WHERE account_id = ?", (account_id,))
            self.db.execute(
                "INSERT INTO calendar_reads (account_id, member_id, read_at) VALUES (?, ?, ?) "
                "ON CONFLICT(account_id) DO UPDATE SET read_at = excluded.read_at",
                (account_id, member.id, stamp),
            )
            for calendar_id, e in found:
                self.db.execute(
                    "INSERT INTO calendar_entries (member_id, account_id, calendar_id, event_id, "
                    "title, location, starts_at, ends_at, all_day, video, busy, source, "
                    "fetched_at, guests, recurring, notes) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        member.id, account_id, calendar_id, e["event_id"], e["title"],
                        e["location"], to_utc_iso(e["starts_at"]), to_utc_iso(e["ends_at"]),
                        int(e["all_day"]), int(e["video"]), int(e["busy"]), e["source"], stamp,
                        e["guests"], int(e["recurring"]), e["notes"],
                    ),
                )  # fmt: skip
                if e["busy"]:
                    self.db.execute(
                        "INSERT INTO calendar_busy (member_id, account_id, starts_at, "
                        "ends_at, fetched_at) VALUES (?, ?, ?, ?, ?)",
                        (member.id, account_id, to_utc_iso(e["starts_at"]),
                         to_utc_iso(e["ends_at"]), stamp),
                    )  # fmt: skip

    # ----- which calendars ----------------------------------------------------------------

    async def _learn_access(self, account_id: int, client: Any) -> None:
        """MV1: whether Themi can write to each chosen calendar, from the calendar list, once
        (a calendar chosen since has none yet)."""
        unknown = self.db.scalar(
            "SELECT 1 FROM member_calendars WHERE account_id = ? AND access_role = ''",
            (account_id,),
        )
        if unknown is None:
            return
        try:
            listed = await client.calendars()
        except Exception as exc:  # next read tries again
            log.info("Couldn't list calendars for account %s (%s)", account_id,
                     type(exc).__name__)  # fmt: skip
            return
        for c in listed:
            ids = {str(c["id"])} | ({"primary"} if c.get("primary") else set())
            for calendar_id in ids:
                self.db.execute(
                    "UPDATE member_calendars SET access_role = ? "
                    "WHERE account_id = ? AND calendar_id = ?",
                    (str(c.get("accessRole") or "reader"), account_id, calendar_id),
                )

    def access(self, account_id: int, calendar_id: str) -> str:
        """MV1: Google's accessRole for one of the calendars read through an account: its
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
        if family is not None or (row is None and calendar_id == "primary"):
            return "owner"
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
                if not account.enabled or not account.allows(CALENDAR_SCOPE):
                    continue
                for calendar_id, name in self.calendars(account.id):
                    if self.access(account.id, calendar_id) in CAN_WRITE:
                        out.append(Writable(account.id, member.id, calendar_id, name))
        seen = {(w.account_id, w.calendar_id) for w in out}
        for row in self.db.query(
            "SELECT c.account_id, c.calendar_id, c.name, a.member_id FROM calendars c "
            "JOIN linked_accounts a ON a.id = c.account_id"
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
            if (
                account.enabled
                and account.allows(CALENDAR_SCOPE)
                and calendar_id in {c for c, _ in self.calendars(account.id)}
            ):
                return account.id
        return None

    def calendars(self, account_id: int) -> list[tuple[str, str]]:
        """(id, name) of the calendars read for an account: the chosen ones, else primary."""
        rows = self.db.query(
            "SELECT calendar_id, name FROM member_calendars WHERE account_id = ? ORDER BY name",
            (account_id,),
        )
        return [(r["calendar_id"], r["name"]) for r in rows] or [("primary", "primary")]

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
                found[(account.id, "primary")] = said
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
        start = datetime.combine(day - timedelta(days=1), time(0), tz)
        end = datetime.combine(day, time(0), tz)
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
        rows = [r for r in rows if r["source"] not in own]
        words = self._words(member)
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
            )
            for r in rows
        ]

    def visible_to(self, viewer: Member) -> list[Member]:
        """Whose event details this person may see: their own, and anyone who shares with
        their partner."""
        return [
            m
            for m in self.store.list_members()
            if m.id == viewer.id
            or self.store.preferences(m.id, CalendarPreferences).calendar_details == "partner"
        ]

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
        family = self.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")
