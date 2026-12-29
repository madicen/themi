"""Themi's grocery list in OurGroceries, kept in step both ways (G1; the `groceries.mirror` job,
every minute) by `themi_home.grocery_sync`.

It's one list for the household, and most of what's on it is crossed off: bought before. So it
differs from the other apps:

- the first sync of a list brings it in whole: items not crossed off as needed, crossed-off ones
  as bought when they were crossed off, so they never look new;
- needing something again brings its crossed-off item back, rather than adding a second one;
- what the list looked like last time (`ourgroceries_seen`) and each row's item id there
  (`remote_id`) are the links. An added item's id is learnt from the next read, by its name, so a
  crash between "added" and "recorded" never adds twice;
- each changed row is sent by itself: `mirror_state` is 'pending' until OurGroceries matches it,
  and a failure is retried later, from 1 minute to an hour. It never blocks the local list.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any

from themi import clock
from themi.localtime import to_utc_iso
from themi.storage.db import Database
from themi_home.connectors.ourgroceries.client import GroceryListClient, MirrorError
from themi_home.groceries import MirroredGroceries
from themi_home.grocery_sync import (
    Book,
    Link,
    Settling,
    There,
    Waits,
    backoff,
    name_of,
    one_by_one,
)

log = logging.getLogger(__name__)


class OurGroceriesBook(Book):
    brings_back = True
    one_copy = False

    def __init__(
        self, db: Database, list_name: str, bought: Callable[[str], object] | None
    ) -> None:
        self.db = db
        self.list_name = list_name
        self.groceries = MirroredGroceries(db)
        self._bought = bought
        self.first = not db.one("SELECT 1 FROM ourgroceries_sync WHERE list_name = ?", (list_name,))
        self._history: set[str] = set()

    def start(self) -> None:
        """The first sync of this list. Another list's snapshot would make a later switch back
        look like a pile of deletes."""
        self.db.execute("DELETE FROM ourgroceries_seen WHERE list_name != ?", (self.list_name,))
        self.db.execute("DELETE FROM ourgroceries_sync WHERE list_name != ?", (self.list_name,))
        self.groceries.forget_ids()

    def links(self) -> dict[str, Link]:
        if self.first:
            return {}
        found: dict[str, Link] = {}
        for r in self.db.query(
            "SELECT s.remote_id, s.value, s.crossed_off, (SELECT MAX(g.id) FROM grocery_list g "
            "WHERE g.remote_id = s.remote_id) AS row FROM ourgroceries_seen s "
            "WHERE s.list_name = ?",
            (self.list_name,),
        ):
            state = "done" if r["crossed_off"] else "shown"
            found[r["remote_id"]] = Link(
                r["remote_id"], r["value"], r["row"],
                "skipped" if name_of(r["value"]) is None else state, True,
            )  # fmt: skip
        return found

    def save(self, link: Link) -> None:
        """The rest is written by `remember`, once the sync is over."""
        if link.state == "shown" and link.row is not None:
            self.groceries.is_there(link.row, link.id)

    def forget(self, item_id: str) -> None:
        pass

    def remember(self, links: dict[str, Link]) -> None:
        self.db.execute("DELETE FROM ourgroceries_seen WHERE list_name = ?", (self.list_name,))
        for link in links.values():
            self.db.execute(
                "INSERT INTO ourgroceries_seen (list_name, remote_id, value, crossed_off) "
                "VALUES (?, ?, ?, ?)",
                (self.list_name, link.id, link.text, int(link.state == "done")),
            )
        self.db.execute(
            "INSERT INTO ourgroceries_sync (list_name, synced_at) VALUES (?, ?) "
            "ON CONFLICT(list_name) DO UPDATE SET synced_at = excluded.synced_at",
            (self.list_name, to_utc_iso(clock.now())),
        )

    # ----- the rows -----------------------------------------------------------------------

    def add(self, name: str, item: There) -> int:
        self._heard(name, item, "needed", clock.now())
        return 1

    def history(self, item: There) -> None:
        name = name_of(item.text)
        if not self.first or name is None or name in self._history:
            return
        self._history.add(name)
        if not self.db.one(
            "SELECT 1 FROM grocery_list WHERE remote_id = ? OR (name = ? AND status = 'needed')",
            (item.id, name),
        ):
            self._heard(name, item, "bought", item.checked_at or clock.now())

    def _heard(self, name: str, item: There, status: str, when: datetime) -> None:
        pantry = self.db.one("SELECT id FROM pantry_items WHERE name = ?", (name,))
        self.groceries.heard(name, item.id, status, when, pantry["id"] if pantry else None)

    def bought(self, name: str, row: int) -> None:
        # Crossing off in the app: by default the row is just marked bought. The app passes
        # the pantry's, so the item goes back to plenty, as with the website's "Got it".
        if self._bought is not None:
            self._bought(name)
        else:
            self.groceries.heard_bought(row)

    def removed(self, name: str, link: Link) -> None:
        self.groceries.heard_gone(link.id)

    def finished_here(self, name: str) -> int | None:
        row = self.db.one(
            "SELECT id FROM grocery_list WHERE name = ? AND status != 'needed' "
            "AND remote_id IS NULL AND mirror_state = 'pending' ORDER BY id DESC LIMIT 1",
            (name,),
        )
        return row["id"] if row else None

    # ----- each row's own turn ------------------------------------------------------------

    def due(self) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT * FROM grocery_list WHERE mirror_state = 'pending' "
            "AND (mirror_after IS NULL OR mirror_after <= ?) ORDER BY id",
            (to_utc_iso(clock.now()),),
        )

    def may_send(self, row: int) -> bool:
        return any(r["id"] == row for r in self.due())

    def failed(self, row: dict[str, Any], error: str) -> None:
        attempts = row["mirror_attempts"] + 1
        self.groceries.not_sent(row["id"], attempts, clock.now() + backoff(attempts), error)


class GroceryMirror:
    def __init__(
        self,
        db: Database,
        client: GroceryListClient,
        bought: Callable[[str], object] | None = None,
    ) -> None:
        self.db = db
        self.client = client
        self.bought = bought
        self._waits = Waits()

    async def sync(self) -> int:
        """Scheduler job: bring in the app's changes, then send Themi's. Returns how many of
        Themi's changes now match."""
        if self._waits.waiting(0):
            return 0
        book = OurGroceriesBook(self.db, self.client.list_name, self.bought)
        try:
            remote = await self.client.items()
        except MirrorError as exc:
            log.warning("OurGroceries sync waits: %s", exc)
            self._waits.failed(0)
            for row in book.due():
                book.failed(row, str(exc))
            return 0
        self._waits.worked(0)
        items = [There(i.id, i.value, i.crossed_off, i.crossed_at) for i in remote]
        if book.first:
            book.start()
            items.sort(key=lambda i: i.checked)  # the active copy first
        settling = Settling(self.db, book, items)
        settling.pull()
        if book.first:  # what's needed and isn't on this list goes onto it
            book.groceries.send_the_rest()
        rows = book.due()
        ids, failed = await one_by_one(
            settling.push(), add=self.client.add, check=self.client.set_crossed_off,
            remove=self.client.remove, fails=MirrorError,
        )  # fmt: skip
        settling.sent(ids, failed)
        there = {link.row: link.id for link in settling.links.values() if link.state == "shown"}
        for row in rows:
            if row["id"] in failed:
                book.failed(row, failed[row["id"]])
            else:
                item_id = there.get(row["id"]) if row["status"] == "needed" else None
                book.groceries.sent(row["id"], row["status"], item_id)
        book.remember(settling.links)
        return sum(row["id"] not in failed for row in rows)
