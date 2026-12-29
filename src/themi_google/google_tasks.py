"""Google Tasks as a voice inbox (GT1a; `themi.voice_inbox` since IN18).

"Hey Google, add a task..." on the family's speakers puts it in that person's
Google Tasks. The family uses their default list ("My Tasks") as a queue for
Themi, so everything on it is taken, what was there at first too. Each minute
(the `google_tasks.inbox` job) Themi's own list there is kept in step first
(GT1b); what's on it that Themi didn't write is a new item as well. An item
that's handled is deleted.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from typing import Any

from themi.accounts import LinkedAccount
from themi.core.services import Services
from themi.voice_inbox import USE, InboxError, Item, VoiceInbox
from themi_google.connectors.google import GoogleAccounts, TokenRevoked
from themi_google.connectors.google.oauth import OAuthError
from themi_google.connectors.gtasks import DEFAULT_LIST, TasksClient, TasksError
from themi_google.google_tasks_list import GoogleTaskList

log = logging.getLogger(__name__)


@contextmanager
def _said() -> Iterator[None]:
    try:
        yield
    except (TasksError, TokenRevoked, OAuthError) as exc:
        raise InboxError(str(exc)) from exc


class GoogleTasksInbox:
    name = "google"
    title = "Google Tasks"
    kind = "google_task"  # how the item shows in the message log
    leaves_old = False

    def __init__(
        self,
        services: Services,
        google: GoogleAccounts,
        base_url: str,
        hub: VoiceInbox,
        task_list: GoogleTaskList,
    ) -> None:
        self.google = google
        self.base_url = base_url
        self.store = services.store
        self.hub = hub
        self.task_list = task_list  # Themi's tasks on Google Tasks (GT1b)

    def client(self, account_id: int) -> TasksClient:
        client = TasksClient(
            self.base_url,
            lambda: self.google.access_token(account_id),
            lambda: self.google.forget_access_token(account_id),
        )
        client.tally = self.google.tally  # UC3
        return client

    async def run(self) -> int:
        """Scheduler job: keep Themi's list in step (GT1b), then handle new items in each
        inbox. Returns how many were handled."""
        for member in self.store.list_members():
            first = next(
                (a for a in self.store.linked_accounts(member.id)
                 if a.provider == self.name and a.used_for(USE)),
                None,
            )  # fmt: skip
            if first is None or not member.reachable:
                continue
            try:  # their first account holds it
                await self.task_list.run(member, first, self.client(first.id))
            except (TasksError, TokenRevoked, OAuthError) as exc:
                log.warning("Themi's list in account %s waits: %s", first.id, exc)
        return await self.hub.run(self.name)

    async def new(self, account: LinkedAccount) -> list[Item]:
        client = self.client(account.id)
        with _said():
            found = [_item(t, DEFAULT_LIST) for t in await client.open_tasks(DEFAULT_LIST)]
        if (theirs := self.task_list.list_id(account)) is not None:
            try:
                found += [_item(t, theirs) for t in await client.open_tasks(theirs)]
            except (TasksError, TokenRevoked, OAuthError) as exc:  # the inbox needn't wait for it
                log.warning("Themi's list in account %s waits: %s", account.id, exc)
        return [i for i in found if not self.task_list.known(account, i.id)]

    async def handled(self, account: LinkedAccount, item_id: str, place: str) -> None:
        with _said():
            await self.client(account.id).delete_task(place, item_id)


def _item(task: dict[str, Any], place: str) -> Item:
    due = str(task.get("due") or "")  # Google keeps only the date
    return Item(
        str(task["id"]), str(task.get("title") or ""), str(task.get("notes") or ""),
        date.fromisoformat(due[:10]) if due else None, place,
    )  # fmt: skip
