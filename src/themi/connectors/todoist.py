"""A small Todoist client (API v1, developer.todoist.com, read December 2026) over `httpx` (IN18).

A person makes a personal API token in Todoist's settings; it opens everything they have there.
Only what Themi needs: whose it is, one project by its name, and that project's tasks: the open
ones, which were ticked off, adding one, ticking one off and deleting it (IN19). Todoist
has no push for a personal token, so callers poll.
"""

from __future__ import annotations

import contextlib
import logging
from dataclasses import dataclass
from datetime import UTC, timedelta
from typing import Any
from urllib.parse import quote

import httpx

from themi import clock
from themi.http import tls
from themi.storage.secrets import Secret

log = logging.getLogger(__name__)

URL = "https://api.todoist.com"
TIMEOUT = 20.0
PAGE = 200  # the most the API returns at once


class TodoistError(Exception):
    """It couldn't be reached, or failed."""


class TokenRefused(TodoistError):
    pass


class _Gone(TodoistError):
    pass


@dataclass(frozen=True)
class Whose:
    address: str
    inbox: str  # its Inbox project's id


class Todoist:
    def __init__(self, base_url: str = URL) -> None:
        self.base = f"{base_url.rstrip('/')}/api/v1"

    async def whose(self, token: Secret) -> Whose:
        body = await self._ask(token, "GET", "/user")
        address, inbox = str(body.get("email") or ""), str(body.get("inbox_project_id") or "")
        if "@" not in address or not inbox:
            raise TodoistError("Todoist didn't say whose token that is")
        return Whose(address.strip().lower(), inbox)

    async def open_tasks(self, token: Secret, project: str) -> list[dict[str, Any]]:
        """The project's tasks that aren't done, oldest first, subtasks among them."""
        found = [
            t for t in await self._pages(token, "/tasks", {"project_id": project})
            if not t.get("checked") and not t.get("is_deleted")
        ]  # fmt: skip
        return sorted(found, key=lambda t: str(t.get("added_at") or ""))

    async def ticked_off(self, token: Secret, project: str) -> set[str]:
        """The ids of the project's tasks that were, in the last two months."""
        now = clock.now().astimezone(UTC)
        params = {
            "project_id": project,
            "since": f"{now - timedelta(days=60):%Y-%m-%dT%H:%M:%SZ}",
            "until": f"{now + timedelta(days=1):%Y-%m-%dT%H:%M:%SZ}",
        }
        done = await self._pages(token, "/tasks/completed/by_completion_date", params)
        return {str(t["id"]) for t in done}

    async def project(self, token: Secret, called: str) -> str:
        """The id of their project with that name, made if there is none."""
        for each in await self._pages(token, "/projects", {}):
            if str(each.get("name") or "").strip().casefold() == called.casefold() and not (
                each.get("is_archived") or each.get("is_deleted")
            ):
                return str(each["id"])
        return _id(await self._ask(token, "POST", "/projects", json={"name": called}))

    async def add(self, token: Secret, project: str, content: str) -> str:
        task = {"content": content, "project_id": project}
        return _id(await self._ask(token, "POST", "/tasks", json=task))

    async def delete(self, token: Secret, task_id: str) -> None:
        with contextlib.suppress(_Gone):
            await self._ask(token, "DELETE", f"/tasks/{quote(task_id, safe='')}")

    async def _pages(
        self, token: Secret, path: str, params: dict[str, str]
    ) -> list[dict[str, Any]]:
        params = {**params, "limit": str(PAGE)}
        found: list[dict[str, Any]] = []
        while True:
            body = await self._ask(token, "GET", path, params=params)
            # The docs have ticked-off tasks under "items", and everything else under "results"
            found += body.get("results") or body.get("items") or []
            if not body.get("next_cursor"):
                return found
            params["cursor"] = str(body["next_cursor"])

    async def close(self, token: Secret, task_id: str) -> None:
        """Ticked off, with its subtasks. One that's gone already is fine."""
        with contextlib.suppress(_Gone):
            await self._ask(token, "POST", f"/tasks/{quote(task_id, safe='')}/close")

    async def _ask(
        self,
        token: Secret,
        method: str,
        path: str,
        params: dict[str, str] | None = None,
        json: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(verify=tls(), timeout=TIMEOUT) as client:
                response = await client.request(
                    method, f"{self.base}{path}", params=params, json=json,
                    headers={"Authorization": f"Bearer {token.reveal()}"},
                )  # fmt: skip
        except (httpx.HTTPError, UnicodeError) as exc:  # a token that can't be sent isn't one
            if isinstance(exc, UnicodeError):
                raise TokenRefused("that isn't a token") from None
            raise TodoistError(f"Todoist couldn't be reached ({type(exc).__name__})") from exc
        status = response.status_code
        if status == 401:
            raise TokenRefused("Todoist refused the token")
        if status == 404:
            raise _Gone("it isn't there any more")
        if status >= 300:
            log.info("Todoist answered %s with HTTP %s", method, status)
            raise TodoistError(f"Todoist answered with HTTP {status}")
        try:
            body = response.json() if response.content else {}
        except ValueError as exc:
            raise TodoistError("Todoist sent something that couldn't be read") from exc
        return body if isinstance(body, dict) else {}


def _id(made: dict[str, Any]) -> str:
    if not made.get("id"):
        raise TodoistError("Todoist didn't say what it made")
    return str(made["id"])
