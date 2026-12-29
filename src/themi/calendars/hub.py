"""The calendar hub (IN5): the services there are, and one person's calendars through whichever
one their account is at. `reader.py` reads through it; nothing outside a service's own code
asks a service directly.

Several places know an event by its id alone, so ids stay unique: an id that could be another
account's too is kept with its account's number in front (`kept_id`), and taken off again
before the service sees it.

The same meeting can be on a person's calendars at two services. `seconds` says which of the
copies Themi leaves out: the ones at a service other than the best copy's, when their shared
UID and their date are the same. Two calendars at one service are left as they are: the "same
event on two of my calendars" setting decides about those.

Writing (IN6a): every event Themi makes has a key, and a row in `calendar_written` with where it
went and the id the service gave it. The row comes before the call, so a try after a lost
answer finds the event instead of making a second one. The table is what says an event is
Themi's; the mark on the event itself is a backup some services drop.

Some services write to an event's guests by themselves whenever it changes. There, nothing
happens to an event with guests unless the caller says the person was told (`guests_ok`).
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, cast
from zoneinfo import ZoneInfo

from themi import clock
from themi.accounts import AccountStore, LinkedAccount
from themi.calendars.event import Change, Draft, Event
from themi.calendars.series import Series
from themi.calendars.service import (
    CalendarError,
    Calendars,
    CalendarService,
    ChangedMeanwhile,
    EventNotFound,
    SeriesCalendars,
)
from themi.localtime import to_utc_iso


class GuestsWouldHear(CalendarError):
    """Its service would email the guests, and nobody has agreed to that."""


class CalendarHub:
    def __init__(self, store: AccountStore) -> None:
        self.store = store
        self.db = store.db
        self.services: dict[str, CalendarService] = {}
        # IN15: told that an event is another one now: (its old id, account, calendar, new id)
        self.followers: list[Callable[[str, int, str, str], None]] = []

    def register(self, service: CalendarService) -> None:
        self.services[service.name] = service

    def service_of(self, account: LinkedAccount) -> CalendarService:
        service = self.services.get(account.provider)
        if service is None:
            raise CalendarError(f"{account.provider} calendars aren't on in this Themi")
        return service

    def open(self, account: LinkedAccount) -> Calendars:
        return self.service_of(account).open(account, self.tz())

    def reads(self, account: LinkedAccount) -> bool:
        """Whether Themi reads this account's calendars now."""
        return account.used_for("calendar") and account.provider in self.services

    def plans(self, account: LinkedAccount) -> bool:
        """Whether what's on its calendars is the person's own plans, not just to see."""
        service = self.services.get(account.provider)
        return service is None or service.plans(account)

    def writes(self, account_id: int) -> bool:
        """Whether an account's service lets Themi write at all."""
        service = self.services.get(self.store.get_linked_account(account_id).provider)
        return service is None or service.can.write

    def kept_id(self, account: LinkedAccount, event_id: str) -> str:
        """An event's id as Themi keeps it."""
        if self.service_of(account).can.unique_ids:
            return event_id
        return f"{account.id}:{event_id}"

    def id_there(self, account: LinkedAccount, kept: str) -> str:
        """An event's id as its service knows it."""
        if self.service_of(account).can.unique_ids:
            return kept
        return kept.removeprefix(f"{account.id}:")

    # ----- one event -------------------------------------------------------------------

    async def get(self, account_id: int, calendar_id: str, kept: str) -> Event:
        account = self.store.get_linked_account(account_id)
        return await self.open(account).get(calendar_id, self.id_there(account, kept))

    async def write(
        self, what_for: str, key: str, account_id: int, calendar_id: str, event: Draft
    ) -> str:
        """The event Themi has under `key`, made or written whole. Returns its id, as kept."""
        account = self.store.get_linked_account(account_id)
        row = self.db.one("SELECT * FROM calendar_written WHERE key = ?", (key,))
        there = row is not None and (row["account_id"], row["calendar_id"]) == (
            account_id, calendar_id,
        )  # fmt: skip
        known = str(row["event_id"] or "") if row is not None and there else ""
        now = to_utc_iso(clock.now())
        if row is None or not there:
            self.db.execute(
                "INSERT INTO calendar_written (key, what_for, account_id, calendar_id, "
                "created_at, changed_at) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (key) DO UPDATE "
                "SET what_for = excluded.what_for, account_id = excluded.account_id, "
                "calendar_id = excluded.calendar_id, event_id = NULL, uid = '', "
                "state = 'waiting', changed_at = excluded.changed_at",
                (key, what_for, account_id, calendar_id, now, now),
            )
        made, uid = await self.open(account).add(
            calendar_id, key, event, self.id_there(account, known) if known else ""
        )
        kept = self.kept_id(account, made)
        self.db.execute(
            "UPDATE calendar_written SET event_id = ?, uid = ?, state = 'on', changed_at = ? "
            "WHERE key = ?",
            (kept, uid, to_utc_iso(clock.now()), key),
        )
        return kept

    async def put(self, account_id: int, calendar_id: str, key: str, event: Draft) -> str:
        """An event of the person's own, put back or moved here: `key` is its id as kept, for
        one put back, else one of Themi's keys. Not a new event of Themi's, so it gets no row;
        one Themi made keeps the row it has. Returns its id, as kept."""
        account = self.store.get_linked_account(account_id)
        made, uid = await self.open(account).add(calendar_id, self.id_there(account, key), event)
        kept = self.kept_id(account, made)
        self.db.execute(
            "UPDATE calendar_written SET event_id = ?, uid = ?, state = 'on', changed_at = ? "
            "WHERE event_id = ?",
            (kept, uid, to_utc_iso(clock.now()), key),
        )
        return kept

    # ----- a series, whole (IN9d) ---------------------------------------------------------

    def carries_series(self, account_id: int) -> bool:
        service = self.services.get(self.store.get_linked_account(account_id).provider)
        return service is not None and service.can.series

    def _series_at(self, account: LinkedAccount) -> SeriesCalendars:
        if not self.service_of(account).can.series:
            raise CalendarError("a series can't be read or made whole there")
        return cast("SeriesCalendars", self.open(account))

    async def series(self, account_id: int, calendar_id: str, kept: str) -> Series:
        """All of a repeating event, by any date's id."""
        account = self.store.get_linked_account(account_id)
        found = await self._series_at(account).series(calendar_id, self.id_there(account, kept))
        return replace(found, id=self.kept_id(account, found.id))

    async def put_series(self, account_id: int, calendar_id: str, key: str, series: Series) -> str:
        """One moved here, as `put`. Its id, as kept."""
        account = self.store.get_linked_account(account_id)
        return self.kept_id(
            account, await self._series_at(account).add_series(calendar_id, key, series)
        )

    def date_id(self, account_id: int, series: str, occurs: str) -> str:
        """The id of one date of a series, both as kept."""
        account = self.store.get_linked_account(account_id)
        there = self.id_there(account, series)
        return self.kept_id(account, self._series_at(account).date_id(there, occurs))

    async def change(
        self,
        account_id: int,
        calendar_id: str,
        kept: str,
        edit: Callable[[Event], Change],
        *,
        guests_ok: bool = False,
    ) -> Event:
        """Read it, change what `edit` says and nothing else, and send the version read. When
        someone else changed it in between: once more, from how it is now. Returns the event as
        it is after."""
        account = self.store.get_linked_account(account_id)
        theirs, event_id = self.open(account), self.id_there(account, kept)
        for last in (False, True):
            event = await theirs.get(calendar_id, event_id)
            if event.cancelled:
                raise EventNotFound("the event was deleted")
            self._guests(account, event, guests_ok)
            change = edit(event)
            try:
                await theirs.change(calendar_id, event, change)
            except ChangedMeanwhile:
                if last:
                    raise
                continue
            return replace(
                event,
                title=event.title if change.title is None else change.title,
                place=event.place if change.place is None else change.place,
            )
        raise AssertionError("unreachable")

    async def remove(
        self, account_id: int, calendar_id: str, kept: str, *, guests_ok: bool = False
    ) -> None:
        account = self.store.get_linked_account(account_id)
        theirs, event_id = self.open(account), self.id_there(account, kept)
        if not self.service_of(account).can.quiet and not guests_ok:
            try:
                self._guests(account, await theirs.get(calendar_id, event_id), guests_ok)
            except EventNotFound:
                self.gone(kept)
                return
        await theirs.remove(calendar_id, event_id)
        self.gone(kept)

    def _guests(self, account: LinkedAccount, event: Event, ok: bool) -> None:
        if (
            (event.guests or not event.organizes)
            and not ok
            and not self.service_of(account).can.quiet
        ):
            raise GuestsWouldHear("its guests would get an email")

    def gone(self, kept: str) -> None:
        """An event that isn't on its calendar any more, whoever took it off."""
        self.db.execute(
            "UPDATE calendar_written SET state = 'gone', changed_at = ? "
            "WHERE event_id = ? AND state != 'gone'",
            (to_utc_iso(clock.now()), kept),
        )

    def moved(self, kept: str, account_id: int, calendar_id: str, new: str) -> None:
        """An event Themi made is on another calendar now, under `new`."""
        self.db.execute(
            "UPDATE calendar_written SET account_id = ?, calendar_id = ?, event_id = ?, "
            "state = 'on', changed_at = ? WHERE event_id = ?",
            (account_id, calendar_id, new, to_utc_iso(clock.now()), kept),
        )

    # ----- a calendar on the move (IN15) --------------------------------------------------

    def follow(self, kept: str, account_id: int, calendar_id: str, new: str) -> None:
        """An event has a copy on another account, and that's the one Themi goes by: whatever is
        kept about it follows."""
        self.moved(kept, account_id, calendar_id, new)
        for told in self.followers:
            told(kept, account_id, calendar_id, new)

    def copies_follow(self, now: Callable[[str], str | None]) -> None:
        """The events of a whole calendar have new ids: a copy shown on the family calendar is
        of the event's new self, though its own mark still says the old."""
        for row in self.db.query(
            "SELECT key, what_for FROM calendar_written WHERE what_for LIKE 'copy:%'"
        ):
            if (is_now := now(row["what_for"].removeprefix("copy:"))) is not None:
                self.db.execute(
                    "UPDATE calendar_written SET what_for = ? WHERE key = ?",
                    (f"copy:{is_now}", row["key"]),
                )

    def copied_from(self) -> dict[str, str]:
        """Each copy Themi keeps, by its id, and what it says it's of."""
        return {
            r["event_id"]: r["what_for"]
            for r in self.db.query(
                "SELECT event_id, what_for FROM calendar_written "
                "WHERE what_for LIKE 'copy:%' AND event_id IS NOT NULL"
            )
        }

    def made_since(self, account_id: int, since: datetime) -> list[dict[str, Any]]:
        """What Themi made itself on an account's calendars, copies of other events aside."""
        return self.db.query(
            "SELECT * FROM calendar_written WHERE account_id = ? AND created_at >= ? "
            "AND state = 'on' AND event_id NOT IN (SELECT new_event FROM calendar_carried "
            "WHERE new_account = ?)",
            (account_id, to_utc_iso(since), account_id),
        )

    def hidden(self) -> set[tuple[int, str]]:
        """Which events aren't shown, as (account, shared id): one of a pair, while both
        accounts are read."""
        return {
            (r["account"], r["uid"])
            for r in self.db.query(
                "SELECT old_account AS account, old_uid AS uid FROM calendar_carried "
                "WHERE state NOT IN ('waiting', 'left', 'failed', 'undoing') AND old_uid != '' "
                "UNION SELECT new_account, new_uid FROM calendar_carried "
                "WHERE state = 'undoing' AND new_uid != ''"
            )
        }

    def copies(self) -> dict[str, dict[str, Any]]:
        """The events that have a copy elsewhere, by their shared id: someone else may still
        read the calendar it was copied from."""
        return {
            r["old_uid"]: r
            for r in self.db.query(
                "SELECT * FROM calendar_carried WHERE new_event != '' AND old_uid != '' "
                "AND state NOT IN ('undoing', 'dropped')"
            )
        }

    def copy_of(self, account_id: int, uid: str, occurs: str) -> str | None:
        """The id its copy has, or that date of it."""
        found = self.copies().get(uid)
        if found is None or found["old_account"] != account_id:
            return None
        return self.date_of(found, occurs)

    def date_of(self, copy: dict[str, Any], occurs: str) -> str:
        if not copy["repeats"] or not occurs:
            return str(copy["new_event"])
        return self.date_id(copy["new_account"], copy["new_event"], occurs)

    # ----- Themi's keys --------------------------------------------------------------------

    def key_of(self, kept: str) -> str:
        """Themi's key for an event it made: before there was a table, its id."""
        found = self.db.scalar("SELECT key FROM calendar_written WHERE event_id = ?", (kept,))
        return str(found) if found else kept

    def what_for(self, kept: str) -> str:
        """What Themi made an event for ("task:12"); "" for one it didn't make."""
        found = self.db.scalar("SELECT what_for FROM calendar_written WHERE event_id = ?", (kept,))
        return str(found or "")

    # ----- the household's calendar as a link (IN10b) ------------------------------------

    def out_uid(self, event_id: str) -> str:
        """An event's shared id in the link's file: this household's, and nothing of the
        event's own id."""
        known = hashlib.sha256(f"{self._home()}|{event_id}".encode()).hexdigest()[:32]
        return f"{self._home()}-{known}"

    def came_back(self, event: Event) -> bool:
        """Whether it's from that file, read again through a calendar that subscribes to it."""
        return event.uid.startswith(f"{self._home()}-")

    def _home(self) -> str:
        family = self.store.get_family()
        seed = family.created_at.isoformat() if family else "themi"
        return f"themi-out-{hashlib.sha256(f'out|{seed}'.encode()).hexdigest()[:12]}"

    def tz(self) -> ZoneInfo:
        family = self.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")


@dataclass(frozen=True)
class Copy:
    """One of the events a person has, for `seconds`."""

    key: Hashable  # whatever tells it apart for the caller
    uid: str
    occurs: str
    service: str
    writable: bool
    main: bool  # on the calendar their new events go to
    account_id: int


def seconds(copies: Iterable[Copy]) -> set[Hashable]:
    """The keys of those left out, as the same event at another service is shown: the one Themi
    can write to, then the one on the calendar their new events go to, then the account linked
    first."""
    same: dict[tuple[str, str], list[Copy]] = {}
    for copy in copies:
        if copy.uid:
            same.setdefault((copy.uid, copy.occurs), []).append(copy)
    out: set[Hashable] = set()
    for group in same.values():
        best = min(group, key=lambda c: (not c.writable, not c.main, c.account_id))
        out |= {c.key for c in group if c.service != best.service}
    return out


def on_calendar(event: Event) -> bool:
    """Whether it's something the person has on: not one they declined, nor one with no
    length."""
    return not event.declined and event.ends > event.starts
