"""The grocery list in a person's own Todoist or Microsoft To Do (IN19).

Each person who switches it on for their account gets a list called Groceries there, kept in step
both ways by `themi_home.grocery_sync` (the `groceries.apps` job, every 2 minutes). What they add
there is theirs. Two people sharing one list is fine: each account's links are its own.

Switching it off leaves their list as it is, and forgets what was on it, so switching it on again
joins the two lists rather than reading what's missing as deleted.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from themi import clock
from themi.accounts import LinkedAccount, Member
from themi.list_apps import ListAccessLost, ListApp, ListAppError, ListApps
from themi_home.groceries import GroceryList
from themi_home.grocery_sync import Link, PersonsBook, Settling, There, Waits, one_by_one

log = logging.getLogger(__name__)

USE = "groceries"  # `LinkedAccount.uses`
CALLED = "Groceries"


class AccountBook(PersonsBook):
    """What Themi knows of the list in one account."""

    def __init__(
        self,
        groceries: GroceryList,
        member: Member,
        pantry_has: Callable[[str], object] | None,
        account_id: int,
        list_id: str,
    ) -> None:
        super().__init__(groceries, member, pantry_has)
        self.account_id = account_id
        self.list_id = list_id
        self.db.execute(
            "DELETE FROM grocery_app_items WHERE account_id = ? AND list_id != ?",
            (account_id, list_id),
        )

    def links(self) -> dict[str, Link]:
        return {
            r["item_id"]: Link(
                r["item_id"], r["text"], r["grocery_id"], r["status"], bool(r["confirmed"])
            )
            for r in self.db.query(
                "SELECT * FROM grocery_app_items WHERE account_id = ?", (self.account_id,)
            )
        }

    def save(self, link: Link) -> None:
        self.db.execute(
            "INSERT INTO grocery_app_items "
            "(account_id, list_id, item_id, text, grocery_id, status, confirmed) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(account_id, item_id) DO UPDATE SET "
            "text = excluded.text, grocery_id = excluded.grocery_id, status = excluded.status, "
            "confirmed = excluded.confirmed",
            (self.account_id, self.list_id, link.id, link.text, link.row, link.state,
             int(link.confirmed)),
        )  # fmt: skip

    def forget(self, item_id: str) -> None:
        self.db.execute(
            "DELETE FROM grocery_app_items WHERE account_id = ? AND item_id = ?",
            (self.account_id, item_id),
        )


class GroceryApps:
    def __init__(
        self,
        groceries: GroceryList,
        apps: ListApps,
        lost: Callable[[LinkedAccount], Awaitable[None]],
        bought: Callable[[str], object],
    ) -> None:
        self.groceries = groceries
        self.store = groceries.services.store
        self.db = groceries.db
        self.apps = apps
        self._lost = lost
        self._bought = bought
        self._waits = Waits()  # by account

    async def sync(self) -> int:
        """Scheduler job: returns how many items the apps put on the grocery list."""
        added = 0
        for member in self.store.list_members():
            for account in self.store.linked_accounts(member.id):
                app = self.apps.apps.get(account.provider)
                if app is None:
                    continue
                if account.uses.get(USE) is False:
                    self._start_again(account)
                elif account.used_for(USE) and not self._waits.waiting(account.id):
                    added += await self._sync_one(app, member, account)
        return added

    def _start_again(self, account: LinkedAccount) -> None:
        self.db.execute("DELETE FROM grocery_app_items WHERE account_id = ?", (account.id,))

    async def _sync_one(self, app: ListApp, member: Member, account: LinkedAccount) -> int:
        try:
            there = await app.open(account, CALLED)
            book = AccountBook(self.groceries, member, self._bought, account.id, there.id)
            known = [link.id for link in book.links().values()]
            items = [There(i.id, i.text, i.done) for i in await there.items(known)]
        except ListAccessLost:
            await self._lost(account)
            return 0
        except ListAppError as exc:
            log.warning("Groceries in %s for account %s wait: %s", app.title, account.id, exc)
            self._waits.failed(account.id)
            self.store.account_sync_failed(account.id, clock.now(), USE)
            return 0
        settling = Settling(self.db, book, items)
        added = settling.pull()

        async def check(item_id: str, _done: bool) -> None:  # nothing's brought back: added again
            await there.check(item_id)

        ids, failed = await one_by_one(
            settling.push(), add=there.add, check=check, remove=there.remove, fails=ListAppError
        )
        settling.sent(ids, failed)
        if failed:
            self._waits.failed(account.id)
        else:
            self._waits.worked(account.id)
        self.store.account_synced(account.id, clock.now(), USE)
        return added
