"""IN20b1: the connection Discord sends events over (its Gateway).

Themi opens it, beats at the pace Discord asks, and resumes the same session after a drop, so
nothing said meanwhile is lost. Discord allows 1,000 fresh sign-ins a day and resets the bot's
token past that, so a resume always comes first and tries back off.

Some closings are for good (a wrong token, permissions that aren't allowed): `Refused`.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import Any

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, WebSocketException

from themi.channels.discord_api import DiscordApi, DiscordError, Sleep
from themi.channels.events import Unreachable

log = logging.getLogger(__name__)

# Servers and their channels, messages in a server, direct messages and reactions to them.
# None needs Discord's approval: the words of other people's talk never reach Themi.
INTENTS = 1 << 0 | 1 << 9 | 1 << 12 | 1 << 13
DISPATCH, BEAT, IDENTIFY, RESUME, RECONNECT, INVALID, HELLO = 0, 1, 2, 6, 7, 9, 10
WRONG_TOKEN = 4004
FOR_GOOD = {WRONG_TOKEN, 4010, 4011, 4012, 4013, 4014}
SESSION_OVER = {4007, 4009}
NO_BEAT_ANSWER = 4900  # ours, to Discord: not 1000 or 1001, which would end the session

OnEvent = Callable[[str, dict[str, Any]], Awaitable[None]]


class Refused(Exception):
    """Discord won't have this bot as it is; trying again changes nothing."""

    def __init__(self, code: int) -> None:
        super().__init__(f"Discord closed the connection for good ({code})")
        self.wrong_token = code == WRONG_TOKEN


class Gateway:
    def __init__(
        self,
        api: DiscordApi,
        on_event: OnEvent,
        *,
        sleep: Sleep = asyncio.sleep,
        rng: random.Random | None = None,
    ) -> None:
        self.api = api
        self.on_event = on_event
        self._sleep = sleep
        self._rng = rng or random.Random()
        self._session = ""  # the session to resume, with where and from which event
        self._resume_url = ""
        self._last: int | None = None
        self._answered = True  # Discord answered the last beat
        self._worked = False  # this connection got as far as a session

    async def run(self, stop: asyncio.Event) -> None:
        """Stay connected until `stop` is set. Raises `Refused` when Discord won't have it."""
        failures = 0
        while not stop.is_set():
            self._worked = False
            try:
                await self._connection(stop)
                continue  # stopping, or Discord asked for a new connection
            except ConnectionClosed as exc:
                code = exc.rcvd.code if exc.rcvd is not None else 0
                if code in FOR_GOOD:
                    raise Refused(code) from exc
                if code in SESSION_OVER:
                    self._forget()
                why = f"closed, {code}"
            except DiscordError as exc:
                if exc.status == 401:
                    raise Refused(WRONG_TOKEN) from exc
                why = f"{exc.status}"
            except (Unreachable, OSError, WebSocketException, TimeoutError) as exc:
                why = type(exc).__name__
            failures = 1 if self._worked else failures + 1
            wait = self._rng.uniform(0, min(60.0, 2.0**failures))
            log.warning("Discord's connection failed (%s); trying again in %.1fs", why, wait)
            await self._sleep(wait)

    def _forget(self) -> None:
        self._session, self._resume_url, self._last = "", "", None

    async def _address(self) -> str:
        if self._session:
            return self._resume_url
        found = await self.api.call("GET", "/gateway/bot")
        left = found.get("session_start_limit") or {}
        if int(left.get("remaining", 1)) <= 0:
            wait = float(left.get("reset_after", 0)) / 1000
            log.warning("Out of Discord sign-ins for today; waiting %.0fs", wait)
            await self._sleep(wait)
        return str(found["url"])

    async def _connection(self, stop: asyncio.Event) -> None:
        """One connection, until it ends or `stop` is set."""
        address = f"{(await self._address()).rstrip('/')}/?v=10&encoding=json"
        async with connect(address, open_timeout=20, max_size=None) as socket:
            stopped = asyncio.ensure_future(stop.wait())
            beating: asyncio.Task[None] | None = None
            try:
                while True:
                    received = asyncio.ensure_future(socket.recv())
                    await asyncio.wait({received, stopped}, return_when=asyncio.FIRST_COMPLETED)
                    if not received.done():
                        received.cancel()
                        with suppress(asyncio.CancelledError, WebSocketException):
                            await received
                        return
                    message = json.loads(received.result())
                    op, data = message.get("op"), message.get("d")
                    if op == HELLO:
                        self._answered = True
                        beating = asyncio.create_task(
                            self._beat(socket, float(data["heartbeat_interval"]) / 1000)
                        )
                        await self._sign_in(socket)
                    elif op == BEAT:  # Discord wants one now
                        await self._send(socket, BEAT, self._last)
                    elif op == RECONNECT:
                        await socket.close(NO_BEAT_ANSWER)
                        return
                    elif op == INVALID:
                        if not data:
                            self._forget()
                        await self._sleep(self._rng.uniform(1, 5))  # as Discord asks
                        await socket.close(NO_BEAT_ANSWER)
                        return
                    elif op == DISPATCH:
                        await self._dispatch(message)
                    elif op == 11:
                        self._answered = True
                        await self.on_event("", {})
            finally:
                stopped.cancel()
                if beating is not None:
                    beating.cancel()

    async def _dispatch(self, message: dict[str, Any]) -> None:
        kind, data = str(message.get("t") or ""), message.get("d") or {}
        if kind == "READY":
            self._session = str(data["session_id"])
            self._resume_url = str(data["resume_gateway_url"])
        if kind in ("READY", "RESUMED"):
            self._worked = True
        await self.on_event(kind, data)
        self._last = message.get("s", self._last)  # after: one not taken is sent again

    async def _sign_in(self, socket: ClientConnection) -> None:
        token = self.api.token.reveal()
        if self._session:
            await self._send(
                socket, RESUME, {"token": token, "session_id": self._session, "seq": self._last}
            )
            return
        about = {"os": "linux", "browser": "themi", "device": "themi"}
        await self._send(
            socket, IDENTIFY, {"token": token, "intents": INTENTS, "properties": about}
        )

    async def _send(self, socket: ClientConnection, op: int, data: Any) -> None:
        await socket.send(json.dumps({"op": op, "d": data}))

    async def _beat(self, socket: ClientConnection, every: float) -> None:
        """Real time, not the injected sleep: it's the connection's own pulse."""
        await asyncio.sleep(every * self._rng.random())
        with suppress(WebSocketException):
            while True:
                if not self._answered:
                    log.info("Discord didn't answer a beat; connecting again")
                    await socket.close(NO_BEAT_ANSWER)
                    return
                self._answered = False
                await self._send(socket, BEAT, self._last)
                await asyncio.sleep(every)
