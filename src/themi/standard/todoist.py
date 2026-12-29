"""Todoist's Inbox as a voice inbox (IN18; `themi.voice_inbox`).

Each person adds their own Todoist on Accounts with an API token. What they put in its Inbox
from then on is taken as something they asked Themi for, and ticked off in Todoist. Two kinds of
task are left alone: a repeating one, since ticking it off only moves it to its next day, and a
subtask, whose words go with the task it's under.

A feature can keep a project of its own there (`themi.list_apps`: Groceries, IN19). Their other
projects are never read.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterator, Mapping
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from functools import partial
from typing import Any
from zoneinfo import ZoneInfo

from themi.accounts import AccountStore, LinkedAccount
from themi.accounts.connections import Connections, NoAnswer, Service, WrongPassword
from themi.channels.kinds import MessageKind
from themi.connectors.todoist import Todoist, TodoistError, TokenRefused
from themi.list_apps import ListAccessLost, ListAppError, ListApps, ListItem
from themi.modules import Module, ModuleContext, Outside, Said, icons
from themi.modules.groups import SERVICES
from themi.storage.secrets import Secret
from themi.voice_inbox import USE, InboxAccessLost, InboxError, Item, VoiceInbox

PROVIDER = "todoist"  # `LinkedAccount.provider`


def service(whose: Callable[[Secret], Any]) -> Service:
    return Service(
        PROVIDER, "Todoist", "Tasks you add by voice or in its app", 80,
        steps=(
            "Open Todoist's settings, then Integrations.",
            "Under Developer, copy your API token, and paste it here.",
        ),
        secret="API token", whose=whose,
        opens="An API token opens everything in your Todoist. Themi's own switches, on the next "
        "page, are the only limit on what it uses.",
        refused="Todoist didn't accept that. Copying the whole API token again usually works.",
        after="Its API token goes on working until you ask Todoist for a new one, in its settings.",
        words={
            USE: "Takes each task you add to your Todoist Inbox as something you asked Themi for, "
            "then ticks it off there. What's there already stays.",
            "groceries": "Keeps a project called Groceries in step with the grocery list, both "
            "ways. Themi makes it if you have none.",
        },
    )  # fmt: skip


@contextmanager
def _said(
    error: type[Exception] = InboxError, lost: type[Exception] = InboxAccessLost
) -> Iterator[None]:
    try:
        yield
    except TokenRefused as exc:
        raise lost(str(exc)) from exc
    except TodoistError as exc:
        raise error(str(exc)) from exc


@contextmanager
def _signing_in() -> Iterator[None]:
    try:
        yield
    except TokenRefused:
        raise WrongPassword from None
    except TodoistError:
        raise NoAnswer from None


class TodoistInbox:
    name = PROVIDER
    title = "Todoist"
    kind = "todoist_task"
    leaves_old = True

    def __init__(self, store: AccountStore, client: Todoist) -> None:
        self.store = store
        self.client = client
        self._inboxes: dict[int, str] = {}  # by account: its Inbox project never changes

    # ----- signing in -------------------------------------------------------------------

    async def whose(self, token: Secret) -> str:
        with _signing_in():
            return (await self.client.whose(token)).address

    async def tried(self, address: str, token: Secret, typed: Mapping[str, str]) -> None:
        with _signing_in():
            await self.client.whose(token)

    # ----- the inbox --------------------------------------------------------------------

    async def new(self, account: LinkedAccount) -> list[Item]:
        token = self.store.refresh_token(account.id)
        with _said():
            if account.id not in self._inboxes:
                self._inboxes[account.id] = (await self.client.whose(token)).inbox
            place = self._inboxes[account.id]
            tasks = await self.client.open_tasks(token, place)
        family = self.store.get_family()
        timezone = ZoneInfo(family.timezone if family else "UTC")
        under: dict[str, list[str]] = {}
        for task in tasks:
            if task.get("parent_id"):
                under.setdefault(str(task["parent_id"]), []).append(str(task.get("content") or ""))
        return [
            _item(t, under.get(str(t["id"]), []), place, timezone) for t in tasks
            if not t.get("parent_id") and not (t.get("due") or {}).get("is_recurring")
        ]  # fmt: skip

    async def handled(self, account: LinkedAccount, item_id: str, place: str) -> None:
        with _said():
            await self.client.close(self.store.refresh_token(account.id), item_id)


def _item(task: dict[str, Any], under: list[str], place: str, timezone: ZoneInfo) -> Item:
    note = str(task.get("description") or "")
    if under:
        note = "; ".join(filter(None, (note, f"under it: {', '.join(under)}")))
    due = _due(str((task.get("due") or {}).get("date") or ""), timezone)
    return Item(str(task["id"]), str(task.get("content") or ""), note, due, place)


def _due(said: str, timezone: ZoneInfo) -> date | datetime | None:
    """A day, a time of day wherever they are, or a moment (it ends in Z)."""
    if not said:
        return None
    try:
        if len(said) == len("2026-10-23"):
            return date.fromisoformat(said)
        when = datetime.fromisoformat(said)
    except ValueError:
        return None
    return when.astimezone(timezone) if when.tzinfo is not None else when


class TodoistLists:
    """IN19: their projects, for the features that keep one."""

    name = PROVIDER
    title = "Todoist"

    def __init__(self, inbox: TodoistInbox, connections: Connections) -> None:
        self.inbox = inbox
        self.connections = connections

    def offer(self, use: str) -> None:
        self.connections.offer(service(self.inbox.whose), use, self.inbox.tried)

    async def open(self, account: LinkedAccount, called: str) -> TodoistProject:
        token = self.inbox.store.refresh_token(account.id)
        with _said(ListAppError, ListAccessLost):  # by name each time: it may have been deleted
            return TodoistProject(
                self.inbox.client, token, await self.inbox.client.project(token, called)
            )


class TodoistProject:
    def __init__(self, client: Todoist, token: Secret, project: str) -> None:
        self.client = client
        self.token = token
        self.id = project

    async def items(self, known: Collection[str]) -> list[ListItem]:
        """Repeating tasks and subtasks aren't items of the list."""
        with _said(ListAppError, ListAccessLost):
            tasks = await self.client.open_tasks(self.token, self.id)
            missing = set(known) - {str(t["id"]) for t in tasks}
            done = await self.client.ticked_off(self.token, self.id) if missing else set[str]()
        found = [
            ListItem(str(t["id"]), str(t.get("content") or "")) for t in tasks
            if str(t["id"]) in known
            or not (t.get("parent_id") or (t.get("due") or {}).get("is_recurring"))
        ]  # fmt: skip
        return found + [ListItem(i, "", done=True) for i in sorted(missing & done)]

    async def add(self, text: str) -> str:
        with _said(ListAppError, ListAccessLost):
            return await self.client.add(self.token, self.id, text)

    async def check(self, item_id: str) -> None:
        with _said(ListAppError, ListAccessLost):
            await self.client.close(self.token, item_id)

    async def remove(self, item_id: str) -> None:
        with _said(ListAppError, ListAccessLost):
            await self.client.delete(self.token, item_id)


class TodoistModule(Module):
    """IN18: each person's own Todoist Inbox, taken in."""

    name = PROVIDER
    message_kinds = (MessageKind(TodoistInbox.kind, "capacity"),)
    title = "Todoist"
    group = SERVICES
    icon = icons.TICK_LINES
    summary = "Tasks added to your Todoist Inbox, by voice or in its app, come into Themi."
    outside = Outside("Todoist")
    kind = "connector"
    sample = (
        Said("You added milk in Todoist, so it's on the grocery list."),
        Said("thanks", me=True),
    )
    website = "Each person adds their own Todoist on Accounts (/accounts)."

    def __init__(self, client: Todoist | None = None) -> None:
        self.client = client or Todoist()

    def install(self, ctx: ModuleContext) -> None:
        inbox = TodoistInbox(ctx.services.store, self.client)
        ctx.get(Connections).offer(service(inbox.whose), USE, inbox.tried)
        hub = ctx.get(VoiceInbox)
        hub.register(inbox)
        ctx.get(ListApps).register(TodoistLists(inbox, ctx.get(Connections)))
        ctx.periodic("todoist.inbox", timedelta(minutes=1), partial(hub.run, PROVIDER))
