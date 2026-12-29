"""Microsoft Graph over `httpx`, as Outlook's services ask it (IN11a).

Every request asks for ids that last (they stay the same when a message moves), and no account has
more than four going at once, which is Microsoft's limit for one mailbox. An access token refused
before its time is dropped and the request tried once more with a new one.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from typing import Any

import httpx

from themi.http import tls
from themi_microsoft.sign_in import AccessTakenBack, MicrosoftAccounts, SignInError

log = logging.getLogger(__name__)

TIMEOUT = 30.0
AT_ONCE = 4
LASTING_IDS = 'IdType="ImmutableId"'


class GraphError(Exception):
    """It couldn't be reached, or failed."""


class Refused(GraphError):
    """This account's sign-in isn't taken any more."""


class Busy(GraphError):
    def __init__(self, seconds: float | None) -> None:
        super().__init__("Microsoft asked Themi to slow down")
        self.seconds = seconds


class NotThere(GraphError):
    pass


class OutOfStep(GraphError):
    """It has been changed since, or is there already."""


class PlaceLost(GraphError):
    """The place to carry on from is no longer valid."""


def _error_code(response: httpx.Response) -> str:
    try:
        return str(response.json()["error"]["code"])
    except (ValueError, KeyError, TypeError):
        return ""


def _seconds(response: httpx.Response) -> float | None:
    try:
        return max(0.0, float(response.headers["Retry-After"]))
    except (KeyError, ValueError):
        return None


class Graph:
    def __init__(self, accounts: MicrosoftAccounts) -> None:
        self.accounts = accounts
        self.base = accounts.config.graph_url.rstrip("/")
        self._turns: dict[int, asyncio.Semaphore] = {}

    def of(self, account_id: int) -> AccountGraph:
        turns = self._turns.setdefault(account_id, asyncio.Semaphore(AT_ONCE))
        return AccountGraph(self, account_id, turns)


class AccountGraph:
    """The requests for one account. `path` begins with a slash, or is a whole address that
    Microsoft gave for the next page."""

    def __init__(self, graph: Graph, account_id: int, turns: asyncio.Semaphore) -> None:
        self.graph = graph
        self.account_id = account_id
        self._at_a_time = turns

    async def get(
        self, path: str, params: Mapping[str, str] | None = None, prefer: str = ""
    ) -> dict[str, Any]:
        return self._json(await self._ask("GET", path, params=params, prefer=prefer))

    async def raw(self, path: str) -> bytes:
        return (await self._ask("GET", path)).content

    async def send(
        self, method: str, path: str, body: Mapping[str, Any] | None = None, version: str = ""
    ) -> dict[str, Any]:
        """`version`: only if it's still at that one."""
        return self._json(await self._ask(method, path, json=body, version=version))

    @staticmethod
    def _json(response: httpx.Response) -> dict[str, Any]:
        try:
            body = response.json() if response.content else {}
        except ValueError as exc:
            raise GraphError("Microsoft sent something that couldn't be read") from exc
        return body if isinstance(body, dict) else {}

    async def _ask(
        self,
        method: str,
        path: str,
        params: Mapping[str, str] | None = None,
        prefer: str = "",
        json: Mapping[str, Any] | None = None,
        version: str = "",
    ) -> httpx.Response:
        base = self.graph.base
        if not path.startswith("/") and not path.startswith(f"{base}/"):
            raise GraphError("that isn't an address at Microsoft Graph")  # the token goes there
        url = f"{base}{path}" if path.startswith("/") else path
        headers = {"Prefer": ", ".join(filter(None, (LASTING_IDS, prefer)))}
        if version:
            headers["If-Match"] = version
        async with self._at_a_time:
            response = await self._once(method, url, params, headers, json)
            if response.status_code == 401:
                self.graph.accounts.forget(self.account_id)
                response = await self._once(method, url, params, headers, json)
        status = response.status_code
        if status < 300:
            return response
        code = _error_code(response)
        log.info("Microsoft Graph refused %s: HTTP %s %s", method, status, code)
        if status == 401:
            raise Refused("Microsoft keeps refusing this account's sign-in")
        if status == 429 or (status == 503 and "Retry-After" in response.headers):
            raise Busy(_seconds(response))
        if status == 410 or code.lower() in ("syncstatenotfound", "resyncrequired"):
            raise PlaceLost("Microsoft no longer knows that place")
        if status in (409, 412):
            raise OutOfStep("it's at another version, or there already")
        if status == 404:
            raise NotThere("it isn't there any more")
        raise GraphError(f"Microsoft answered with HTTP {status}")

    async def _once(
        self,
        method: str,
        url: str,
        params: Mapping[str, str] | None,
        headers: Mapping[str, str],
        json: Mapping[str, Any] | None,
    ) -> httpx.Response:
        try:
            token = await self.graph.accounts.access_token(self.account_id)
        except AccessTakenBack as exc:
            raise Refused(str(exc)) from exc
        except SignInError as exc:
            raise GraphError(str(exc)) from exc
        try:
            async with httpx.AsyncClient(verify=tls(), timeout=TIMEOUT) as client:
                return await client.request(
                    method, url, params=params, json=json,
                    headers={**headers, "Authorization": f"Bearer {token.reveal()}"},
                )  # fmt: skip
        except httpx.HTTPError as exc:
            raise GraphError(f"Microsoft couldn't be reached ({type(exc).__name__})") from exc
