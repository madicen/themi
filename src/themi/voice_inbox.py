"""What someone adds to a list at another service, taken as something they said to Themi (GT1a;
IN18: at any service).

"Hey Google, add a task..." lands in Google Tasks; other speakers, watches and phones fill
Todoist's Inbox or Microsoft To Do's Tasks. A person who lets Themi use such an account (its
"tasks" use) has that list as a queue for Themi. Each service (`InboxService`) answers two
things: what's new, and that an item is handled. The rest is here, once a minute for each:

- an item not seen before goes to the agent as that person's message, and the reply reaches them
  in chat, as for anything they send; what it leads to (a grocery item, a task, a calendar event)
  goes through the trust tiers as usual;
- once it's handled, the service is told, and takes it off the list in its own way. That needs no
  yes (decided 2026-10-30). If that fails it's tried again, without handling the item twice;
- if no AI backend answers, the item stays and waits an hour before it's tried again, so a busy
  model doesn't answer "busy" every minute;
- at a service with `leaves_old`, what was on the list when the account was let in stays there: it
  may be years of someone's own to-dos.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Protocol

from themi import clock
from themi.accounts import AccountStore, LinkedAccount, Member
from themi.localtime import time_words, to_utc_iso

log = logging.getLogger(__name__)

USE = "tasks"  # `LinkedAccount.uses`
RETRY_AFTER = timedelta(hours=1)
MAX_TITLE = 300
MAX_NOTES = 500
STARTED = "started"  # the reading's place, once what was there at first is known


class InboxError(Exception):
    """The service couldn't be asked just now."""


class InboxAccessLost(InboxError):
    """The service refuses the account's sign-in."""


@dataclass(frozen=True)
class Item:
    id: str
    title: str
    note: str = ""
    due: date | datetime | None = None  # with a time of day where the service has one
    place: str = ""  # the list it's on, as the service names it


class InboxService(Protocol):
    @property
    def name(self) -> str: ...  # `LinkedAccount.provider`

    @property
    def title(self) -> str: ...  # "Google Tasks"

    @property
    def kind(self) -> str: ...  # how its items show in the message log

    @property
    def leaves_old(self) -> bool: ...

    async def new(self, account: LinkedAccount) -> list[Item]:
        """What's on the list and not done, oldest first. Raises `InboxError`."""
        ...

    async def handled(self, account: LinkedAccount, item_id: str, place: str) -> None:
        """Take it off the list; one that's gone already is fine. Raises `InboxError`."""
        ...


def as_message(member: Member, item: Item, title: str) -> str:
    """The item in words, as if they'd sent it. It's their own words, said somewhere else."""
    # "asked to add": the person's own request, as the trust tiers read one (an item
    # they asked for by name goes on a list without a card).
    said = f'{member.name} asked to add "{_short(item.title, MAX_TITLE)}" to {title}'
    if item.due is not None:
        said += f", due {item.due:%A %-d %B}"
        if isinstance(item.due, datetime):
            said += f" at {time_words(item.due.time())}"
    if note := _short(item.note, MAX_NOTES):
        said += f', with the note "{note}"'
    return said + ". Take it as something they asked for."


def _short(text: str, most: int) -> str:
    return " ".join(text.split())[:most]


class VoiceInbox:
    def __init__(
        self,
        store: AccountStore,
        take_in: Callable[[Member, str, str], Awaitable[bool]],
        lost: Callable[[LinkedAccount], Awaitable[None]],
    ) -> None:
        """`take_in` is the agent's: False when no AI backend answered. `lost` tells an account's
        owner that its sign-in is refused."""
        self.store = store
        self.db = store.db
        self._take_in = take_in
        self._lost = lost
        self.services: dict[str, InboxService] = {}

    def register(self, service: InboxService) -> None:
        self.services[service.name] = service

    async def run(self, name: str) -> int:
        """Scheduler job: the new items at one service, for everyone. Returns how many were
        handled."""
        service = self.services[name]
        handled = 0
        for member in self.store.list_members():
            if not member.reachable:
                continue
            for account in self.store.linked_accounts(member.id):
                if account.provider != name:
                    continue
                if account.uses.get(USE) is False:
                    self._start_again(account)
                elif account.used_for(USE):
                    handled += await self._empty(service, member, account)
        return handled

    async def _empty(self, service: InboxService, member: Member, account: LinkedAccount) -> int:
        now = clock.now()
        try:
            await self._finish_handled(service, account)
            items = await service.new(account)
        except InboxAccessLost:
            await self._lost(account)
            return 0
        except InboxError as exc:
            log.warning("%s for account %s waits: %s", service.title, account.id, exc)
            self.store.account_sync_failed(account.id, now, USE)
            return 0
        self.store.account_synced(account.id, now, USE)
        if service.leaves_old and not self.store.account_reading(account.id, USE).place:
            with self.db.transaction():
                for item in items:
                    self._note(account, item, "", "removed")
                self.store.account_synced_to(account.id, STARTED, USE)
            return 0
        handled = 0
        for item in items:
            row = self.db.one(
                "SELECT status, retry_after FROM voice_inbox WHERE account_id = ? AND item_id = ?",
                (account.id, item.id),
            )
            if row is not None and (
                row["status"] != "waiting" or row["retry_after"] > to_utc_iso(now)
            ):
                continue
            if not item.title.strip():
                continue  # an empty item says nothing; it's left for them
            text = as_message(member, item, service.title)
            if not await self._take_in(member, text, service.kind):
                self._note(account, item, text, "waiting", now + RETRY_AFTER)
                return handled  # the model isn't answering: the rest wait too
            self._note(account, item, text, "handled")
            handled += 1
            try:
                await service.handled(account, item.id, item.place)
            except InboxError as exc:
                log.warning("Couldn't take a handled item off %s yet: %s", service.title, exc)
                continue
            self._removed(account, item.id)
        return handled

    async def _finish_handled(self, service: InboxService, account: LinkedAccount) -> None:
        """Items handled earlier that the service couldn't be told about."""
        for row in self.db.query(
            "SELECT item_id, list_id FROM voice_inbox WHERE account_id = ? AND status = 'handled'",
            (account.id,),
        ):
            await service.handled(account, row["item_id"], row["list_id"])
            self._removed(account, row["item_id"])

    def _start_again(self, account: LinkedAccount) -> None:
        """Switched off: what they add from now on is their own, until it's on again."""
        if self.store.account_reading(account.id, USE).place:
            self.store.account_synced_to(account.id, "", USE)

    def _note(
        self,
        account: LinkedAccount,
        item: Item,
        text: str,
        status: str,
        retry: datetime | None = None,
    ) -> None:
        self.db.execute(
            "INSERT INTO voice_inbox (account_id, item_id, text, status, retry_after, created_at, "
            "list_id) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(account_id, item_id) "
            "DO UPDATE SET status = excluded.status, retry_after = excluded.retry_after",
            (
                account.id,
                item.id,
                text,
                status,
                to_utc_iso(retry) if retry else None,
                to_utc_iso(clock.now()),
                item.place,
            ),
        )

    def _removed(self, account: LinkedAccount, item_id: str) -> None:
        self.db.execute(
            "UPDATE voice_inbox SET status = 'removed' WHERE account_id = ? AND item_id = ?",
            (account.id, item_id),
        )
