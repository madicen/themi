"""Microsoft To Do's Tasks list as a voice inbox (IN18; `themi.voice_inbox`).

Only the built-in list that To Do calls Tasks is read: never one they made, one that's shared,
or their flagged emails. A task taken in is marked completed. One that repeats is left alone,
since completing it may only bring the next.

A feature can keep a list of its own there too (`themi.list_apps`: Groceries, IN19).
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

from themi.accounts import AccountStore, LinkedAccount
from themi.list_apps import ListAccessLost, ListAppError, ListItem
from themi.mail.message import html_to_text
from themi.voice_inbox import InboxAccessLost, InboxError, Item
from themi_microsoft.graph import AccountGraph, Graph, GraphError, NotThere, Refused
from themi_microsoft.sign_in import PROVIDER

DONE = "completed"
MOST = 5000  # in one list


@contextmanager
def _said(
    error: type[Exception] = InboxError, lost: type[Exception] = InboxAccessLost
) -> Iterator[None]:
    try:
        yield
    except Refused as exc:
        raise lost(str(exc)) from exc
    except GraphError as exc:
        raise error(str(exc)) from exc


class ToDoInbox:
    name = PROVIDER
    title = "Microsoft To Do"
    kind = "todo_task"
    leaves_old = True

    def __init__(self, store: AccountStore, graph: Graph) -> None:
        self.store = store
        self.graph = graph
        self._lists: dict[int, str] = {}  # by account: its Tasks list

    async def new(self, account: LinkedAccount) -> list[Item]:
        graph = self.graph.of(account.id)
        with _said():
            place = self._lists.get(account.id) or await self._tasks_list(graph)
            self._lists[account.id] = place
            tasks = await _open_tasks(graph, place)
        family = self.store.get_family()
        timezone = ZoneInfo(family.timezone if family else "UTC")
        return [_item(t, place, timezone) for t in tasks if not t.get("recurrence")]

    async def handled(self, account: LinkedAccount, item_id: str, place: str) -> None:
        with _said():
            await _complete(self.graph.of(account.id), place, item_id)

    @staticmethod
    async def _tasks_list(graph: AccountGraph) -> str:
        for each in await _pages(graph, "/me/todo/lists", {}):
            if each.get("wellknownListName") == "defaultList":
                return str(each["id"])
        raise InboxError("it has no Tasks list")


class ToDoLists:
    """IN19: their lists, for the features that keep one."""

    name = PROVIDER
    title = "Microsoft To Do"

    def __init__(self, graph: Graph, offer: Callable[[str], None]) -> None:
        self.graph = graph
        self._offer = offer

    def offer(self, use: str) -> None:
        self._offer(use)

    async def open(self, account: LinkedAccount, called: str) -> ToDoList:
        graph = self.graph.of(account.id)
        with _said(ListAppError, ListAccessLost):  # by name each time: it may have been deleted
            for each in await _pages(graph, "/me/todo/lists", {}):
                if str(each.get("displayName") or "").strip().casefold() == called.casefold():
                    return ToDoList(graph, str(each["id"]))
            made = await graph.send("POST", "/me/todo/lists", {"displayName": called})
            return ToDoList(graph, _id(made))


class ToDoList:
    def __init__(self, graph: AccountGraph, list_id: str) -> None:
        self.graph = graph
        self.id = list_id

    async def items(self, known: Collection[str]) -> list[ListItem]:
        """Repeating tasks aren't items of the list."""
        with _said(ListAppError, ListAccessLost):
            found = [
                ListItem(str(t["id"]), str(t.get("title") or ""))
                for t in await _open_tasks(self.graph, self.id)
                if str(t["id"]) in known or not t.get("recurrence")
            ]
            for item_id in sorted(set(known) - {i.id for i in found}):
                with contextlib.suppress(NotThere):  # deleted
                    task = await self.graph.get(_task(self.id, item_id))
                    done = task.get("status") == DONE
                    found.append(ListItem(item_id, str(task.get("title") or ""), done))
        return found

    async def add(self, text: str) -> str:
        with _said(ListAppError, ListAccessLost):
            return _id(await self.graph.send("POST", _tasks(self.id), {"title": text}))

    async def check(self, item_id: str) -> None:
        with _said(ListAppError, ListAccessLost):
            await _complete(self.graph, self.id, item_id)

    async def remove(self, item_id: str) -> None:
        with _said(ListAppError, ListAccessLost), contextlib.suppress(NotThere):
            await self.graph.send("DELETE", _task(self.id, item_id))


def _tasks(list_id: str) -> str:
    return f"/me/todo/lists/{quote(list_id, safe='')}/tasks"


def _task(list_id: str, task_id: str) -> str:
    return f"{_tasks(list_id)}/{quote(task_id, safe='')}"


def _id(made: dict[str, Any]) -> str:
    if not made.get("id"):
        raise GraphError("Microsoft didn't say what it made")
    return str(made["id"])


async def _open_tasks(graph: AccountGraph, list_id: str) -> list[dict[str, Any]]:
    """The ones that aren't completed, oldest first."""
    asked = {"$filter": f"status ne '{DONE}'", "$top": "100"}
    tasks = [t for t in await _pages(graph, _tasks(list_id), asked) if t.get("status") != DONE]
    return sorted(tasks, key=lambda t: str(t.get("createdDateTime") or ""))


async def _complete(graph: AccountGraph, list_id: str, task_id: str) -> None:
    with contextlib.suppress(NotThere):
        await graph.send("PATCH", _task(list_id, task_id), {"status": DONE})


async def _pages(graph: AccountGraph, path: str, params: dict[str, str]) -> list[dict[str, Any]]:
    page = await graph.get(path, params)
    found: list[dict[str, Any]] = list(page.get("value", []))
    while page.get("@odata.nextLink"):
        if len(found) >= MOST:  # half a list would look like the rest had been deleted
            raise GraphError("the list is too long to read")
        page = await graph.get(str(page["@odata.nextLink"]))
        found += page.get("value", [])
    return found


def _item(task: dict[str, Any], place: str, timezone: ZoneInfo) -> Item:
    body = task.get("body") or {}
    note = str(body.get("content") or "")
    if body.get("contentType") == "html":
        note = html_to_text(note)
    return Item(
        str(task["id"]), str(task.get("title") or ""), note,
        _day(task.get("dueDateTime") or {}, timezone), place,
    )  # fmt: skip


def _day(said: dict[str, Any], timezone: ZoneInfo) -> date | None:
    """To Do keeps a day, not a time. It may be midnight where they are, written in UTC."""
    try:
        when = datetime.fromisoformat(str(said.get("dateTime") or "")[:19])
    except ValueError:
        return None
    if said.get("timeZone") == "UTC" and (when.hour or when.minute):
        return when.replace(tzinfo=UTC).astimezone(timezone).date()
    return when.date()
