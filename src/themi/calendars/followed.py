"""The events on the household's calendar that follow something of Themi's (a task, an upkeep
item): which there are, and writing them. Someone's yes put each one there; from then on it's
kept true without asking again."""

from __future__ import annotations

from typing import Any

from themi import clock
from themi.accounts import AccountStore
from themi.calendars.event import Draft
from themi.calendars.household import HouseholdCalendar, event_id
from themi.localtime import to_utc_iso


class FollowedEvents:
    """`source` says whose they are ("task")."""

    def __init__(self, store: AccountStore, calendar: HouseholdCalendar, source: str) -> None:
        self.store = store
        self.db = store.db
        self.calendar = calendar
        self.source = source
        calendar.hub.followers.append(self._moved)

    def _moved(self, event: str, account_id: int, calendar_id: str, new: str) -> None:
        """IN15: it's on another account's calendar now."""
        self.db.execute(
            "UPDATE calendar_events SET account_id = ?, calendar_id = ?, event_id = ? "
            "WHERE source = ? AND event_id = ?",
            (account_id, calendar_id, new, self.source, event),
        )

    def get(self, source_id: int) -> dict[str, Any] | None:
        return self.db.one(
            "SELECT * FROM calendar_events WHERE source = ? AND source_id = ?",
            (self.source, source_id),
        )

    def follow(self, source_id: int) -> None:
        """It was approved: the next `write` puts it on the calendar."""
        family = self.store.get_family()
        seed = family.created_at.isoformat() if family else "themi"
        self.db.execute(
            "INSERT INTO calendar_events (source, source_id, event_id, created_at) "
            "VALUES (?, ?, ?, ?) ON CONFLICT (source, source_id) DO NOTHING",
            (self.source, source_id, event_id(self.source, source_id, seed),
             to_utc_iso(clock.now())),
        )  # fmt: skip

    async def write(self, row: dict[str, Any], event: Draft) -> None:
        account_id, calendar_id = row["account_id"], row["calendar_id"]
        if account_id is None or calendar_id is None:
            target = await self.calendar.target()
            account_id, calendar_id = target.account.id, target.calendar_id
            self.db.execute(
                "UPDATE calendar_events SET account_id = ?, calendar_id = ? WHERE id = ?",
                (account_id, calendar_id, row["id"]),
            )
        hub = self.calendar.hub
        kept = await hub.write(
            f"{self.source}:{row['source_id']}", hub.key_of(row["event_id"]),
            account_id, calendar_id, event,
        )  # fmt: skip
        self.db.execute("UPDATE calendar_events SET event_id = ? WHERE id = ?", (kept, row["id"]))
        self._mark(row["id"], "synced")

    async def remove(self, row: dict[str, Any]) -> None:
        if row["state"] != "deleted" and row["calendar_id"] and row["account_id"]:
            await self.calendar.hub.remove(row["account_id"], row["calendar_id"], row["event_id"])
        self._mark(row["id"], "deleted")

    def _mark(self, row_id: int, state: str) -> None:
        self.db.execute(
            "UPDATE calendar_events SET state = ?, synced_at = ? WHERE id = ?",
            (state, to_utc_iso(clock.now()), row_id),
        )
