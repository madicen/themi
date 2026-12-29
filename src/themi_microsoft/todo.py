"""Microsoft To Do's Tasks list as a voice inbox (IN18; `themi.voice_inbox`).

Only the built-in list that To Do calls Tasks is read: never one they made, one that's shared,
or their flagged emails. A task taken in is marked completed. One that repeats is left alone,
since completing it may only bring the next.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

from themi.accounts import AccountStore, LinkedAccount
from themi.mail.message import html_to_text
from themi.voice_inbox import InboxAccessLost, InboxError, Item
from themi_microsoft.graph import AccountGraph, Graph, GraphError, NotThere, Refused
from themi_microsoft.sign_in import PROVIDER

DONE = "completed"
MOST = 1000  # tasks read from the list at once


@contextmanager
def _said() -> Iterator[None]:
    try:
        yield
    except Refused as exc:
        raise InboxAccessLost(str(exc)) from exc
    except GraphError as exc:
        raise InboxError(str(exc)) from exc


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
            tasks = await _pages(
                graph, f"/me/todo/lists/{quote(place, safe='')}/tasks",
                {"$filter": f"status ne '{DONE}'", "$top": "100"},
            )  # fmt: skip
        family = self.store.get_family()
        timezone = ZoneInfo(family.timezone if family else "UTC")
        tasks.sort(key=lambda t: str(t.get("createdDateTime") or ""))
        return [
            _item(t, place, timezone) for t in tasks
            if t.get("status") != DONE and not t.get("recurrence")
        ]  # fmt: skip

    async def handled(self, account: LinkedAccount, item_id: str, place: str) -> None:
        path = f"/me/todo/lists/{quote(place, safe='')}/tasks/{quote(item_id, safe='')}"
        with _said():
            try:
                await self.graph.of(account.id).send("PATCH", path, {"status": DONE})
            except NotThere:
                return

    @staticmethod
    async def _tasks_list(graph: AccountGraph) -> str:
        for each in await _pages(graph, "/me/todo/lists", {}):
            if each.get("wellknownListName") == "defaultList":
                return str(each["id"])
        raise InboxError("it has no Tasks list")


async def _pages(graph: AccountGraph, path: str, params: dict[str, str]) -> list[dict[str, Any]]:
    page = await graph.get(path, params)
    found: list[dict[str, Any]] = list(page.get("value", []))
    while page.get("@odata.nextLink"):
        if len(found) >= MOST:
            break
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
