"""IN20b1: the little of Discord's web API that Themi uses, over httpx.

A refusal becomes a `DiscordError` with Discord's own code. A 429 waits as long as Discord
says (through the injected sleep, so tests never wait) and tries again, as does an answer that
never came: a new message carries a one-time value (`nonce`) that Discord checks for the past
few minutes, so trying again doesn't post it twice.

Not a library: the Discord plan's choice, as for Slack.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlparse

import httpx

from themi.channels.events import MaybeSent, Unreachable
from themi.http import tls
from themi.storage.secrets import Secret

log = logging.getLogger(__name__)

DISCORD_API = "https://discord.com/api/v10"
FILE_HOSTS = ("cdn.discordapp.com", "media.discordapp.net")
ATTEMPTS = 3
TIMEOUT = 20.0

Sleep = Callable[[float], Awaitable[None]]


class DiscordError(Exception):
    """Discord said no: the HTTP status, and its own code for why (0 when it gave none)."""

    def __init__(self, what: str, status: int, code: int = 0, message: str = "") -> None:
        super().__init__(f"Discord {what}: {status} {message or 'no reason given'} ({code})")
        self.status = status
        self.code = code
        self.message = message


class DiscordApi:
    def __init__(
        self,
        token: Secret,
        *,
        base_url: str = DISCORD_API,
        sleep: Sleep = asyncio.sleep,
        rng: random.Random | None = None,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self.token = token
        self.base_url = base_url.rstrip("/")
        self._sleep = sleep
        self._rng = rng or random.Random()
        self._http = http
        self._own_http = http is None

    @property
    def http(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=TIMEOUT, verify=tls())
        return self._http

    async def close(self) -> None:
        if self._http is not None and self._own_http:
            await self._http.aclose()
            self._http = None

    async def call(
        self,
        method: str,
        path: str,
        body: Any = None,
        *,
        what: str = "",
        file: tuple[str, bytes] | None = None,
        params: dict[str, Any] | None = None,
        attempts: int = ATTEMPTS,
        sends: bool = False,
    ) -> Any:
        """The answer's JSON (None when there's none). `what`: the call in the logs, where the
        path itself may hold a secret. `sends`: a new message, so one whose answer never came
        is `MaybeSent`."""
        what = what or f"{method} {path}"
        maybe = False
        for attempt in range(attempts):
            last = attempt == attempts - 1
            try:
                response = await self._once(method, path, body, file, params)
            except httpx.HTTPError as exc:
                maybe = maybe or not isinstance(exc, httpx.ConnectError | httpx.ConnectTimeout)
                if last:
                    if sends and maybe:
                        raise MaybeSent(type(exc).__name__) from exc
                    raise Unreachable(f"Discord {what}: {type(exc).__name__}") from exc
                await self._sleep(self._rng.uniform(0, 2.0**attempt))
                continue
            if response.status_code == 429 and not last:
                await self._sleep(_retry_after(response))
                continue
            if response.status_code >= 500:
                if last:
                    raise Unreachable(f"Discord {what}: {response.status_code}")
                await self._sleep(self._rng.uniform(0, 2.0**attempt))
                continue
            if response.status_code >= 400:
                raise _refusal(what, response)
            return response.json() if response.content else None
        raise AssertionError("unreachable")  # pragma: no cover

    async def _once(
        self,
        method: str,
        path: str,
        body: Any,
        file: tuple[str, bytes] | None,
        params: dict[str, Any] | None,
    ) -> httpx.Response:
        sent: dict[str, Any] = {}
        if file is not None:
            sent["data"] = {"payload_json": json.dumps(body or {})}
            sent["files"] = {"files[0]": file}
        elif body is not None:
            sent["json"] = body
        return await self.http.request(
            method,
            f"{self.base_url}{path}",
            headers={"Authorization": f"Bot {self.token.reveal()}"},
            params=params,
            **sent,
        )

    async def download(self, url: str, limit: int) -> bytes | None:
        """A file someone sent, held in memory; None when it's larger than `limit` or isn't on
        Discord. Its address is signed, so the token isn't sent."""
        host = urlparse(url).hostname or ""
        if host not in (*FILE_HOSTS, urlparse(self.base_url).hostname):
            log.warning("Not downloading a Discord file from another host")
            return None
        async with self.http.stream("GET", url) as response:
            if response.status_code != 200:
                raise DiscordError("download", response.status_code)
            data = bytearray()
            async for chunk in response.aiter_bytes():
                data.extend(chunk)
                if len(data) > limit:
                    return None
            return bytes(data)


def _refusal(what: str, response: httpx.Response) -> DiscordError:
    try:
        said = response.json()
    except ValueError:
        said = {}
    if not isinstance(said, dict):
        said = {}
    return DiscordError(
        what, response.status_code, int(said.get("code") or 0), str(said.get("message") or "")
    )


def _retry_after(response: httpx.Response) -> float:
    try:
        said = response.json()
        return max(0.0, float(said["retry_after"]))
    except (ValueError, KeyError, TypeError):
        pass
    try:
        return max(0.0, float(response.headers.get("Retry-After", "1")))
    except ValueError:
        return 1.0
