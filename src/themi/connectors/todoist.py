"""A small Todoist client (API v1, developer.todoist.com, read December 2026) over `httpx` (IN18).

A person makes a personal API token in Todoist's settings; it opens everything they have there.
Only what Themi needs: whose it is, the open tasks of a project, and ticking one off. Todoist
has no push for a personal token, so callers poll.
"""

from __future__ import annotations

import contextlib
import logging
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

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
        found: list[dict[str, Any]] = []
        params = {"project_id": project, "limit": str(PAGE)}
        while True:
            body = await self._ask(token, "GET", "/tasks", params=params)
            found += [
                t for t in body.get("results", []) if not t.get("checked") and not t["is_deleted"]
            ]
            if not body.get("next_cursor"):
                return sorted(found, key=lambda t: str(t.get("added_at") or ""))
            params["cursor"] = str(body["next_cursor"])

    async def close(self, token: Secret, task_id: str) -> None:
        """Ticked off, with its subtasks. One that's gone already is fine."""
        with contextlib.suppress(_Gone):
            await self._ask(token, "POST", f"/tasks/{quote(task_id, safe='')}/close")

    async def _ask(
        self, token: Secret, method: str, path: str, params: dict[str, str] | None = None
    ) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(verify=tls(), timeout=TIMEOUT) as client:
                response = await client.request(
                    method, f"{self.base}{path}", params=params,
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
