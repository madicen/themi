"""A change Themi just made on a calendar, in what's kept of it (AR8a): shown now, not at the
next read (`CalendarReader.refresh`, which keeps the rest of it)."""

from __future__ import annotations

from datetime import datetime

from themi import clock
from themi.localtime import to_utc_iso
from themi.storage.db import Database


class KeptEntries:
    def __init__(self, db: Database) -> None:
        self.db = db

    def add(
        self,
        readers: list[tuple[int, int]],  # (member, their account), each of whom sees it
        calendar_id: str,
        event_id: str,
        title: str,
        location: str,
        starts: datetime,
        ends: datetime,
        *,
        all_day: bool,
        busy: bool,
        source: str,
    ) -> None:
        """In place of what was kept of the event."""
        self.remove(event_id)
        for member_id, account_id in readers:
            self.db.execute(
                "INSERT INTO calendar_entries (member_id, account_id, calendar_id, event_id, "
                "title, location, starts_at, ends_at, all_day, video, busy, source, fetched_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)",
                (
                    member_id, account_id, calendar_id, event_id, title, location,
                    to_utc_iso(starts), to_utc_iso(ends), int(all_day), int(busy), source,
                    to_utc_iso(clock.now()),
                ),
            )  # fmt: skip

    def change(
        self,
        event_id: str,
        title: str,
        location: str,
        starts: datetime,
        ends: datetime,
        *,
        all_day: bool,
    ) -> None:
        """For everyone it's kept for."""
        self.db.execute(
            "UPDATE calendar_entries SET title = ?, location = ?, starts_at = ?, ends_at = ?, "
            "all_day = ? WHERE event_id = ?",
            (title, location, to_utc_iso(starts), to_utc_iso(ends), int(all_day), event_id),
        )

    def remove(self, event_id: str) -> None:
        self.db.execute("DELETE FROM calendar_entries WHERE event_id = ?", (event_id,))
