"""IN17a: one connection to a Home Assistant, over its WebSocket API.

https://contributors.home-assistant.io/core/internals/websocket-api/ (read 2026-12-29):

- It says `auth_required`; the token goes back; it says `auth_ok`, or `auth_invalid` and hangs up.
- Every message sent has a new, higher `id`, which the answer (`result`) has too.
- `subscribe_entities` with `entity_ids` sends those entities' full states first, then only what
  changes: `a` added, `c` changed (`+`, and attributes gone under `-`), `r` removed. In each, `s`
  is the state and `a` the attributes. Ids it doesn't have are ignored.
- `ping` is answered by `pong`.

- `call_service` starts something ("action"). A refusal comes back as an error.

This is only the wire. What may be sent is `ALLOWED`, and the two things a vacuum may be told
(IN17b): there's no way to call any other action, or either of those for anything else.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable, Iterable
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Any, Protocol

from themi.storage.secrets import Secret

log = logging.getLogger(__name__)

WAIT = 15.0  # seconds for an answer
# The commands Themi sends, besides `Link.tell_vacuum`'s
ALLOWED = frozenset({"get_states", "subscribe_entities", "ping"})
START, GO_HOME = "start", "return_to_base"
VACUUM_ACTIONS = frozenset({START, GO_HOME})


class HomeAssistantError(Exception):
    """It couldn't be reached, or said no. The words are for the person."""


class TokenRefused(HomeAssistantError):
    """The token doesn't work: a new one fixes it."""


class Wire(Protocol):
    """A WebSocket. `recv` raises `Closed` once it has ended."""

    async def send(self, message: str) -> None: ...
    async def recv(self) -> str: ...
    async def close(self) -> None: ...


class Closed(Exception):
    pass


Connect = Callable[[str], Awaitable[Wire]]  # from its address; HomeAssistantError when it can't


@dataclass(frozen=True)
class Entity:
    entity_id: str
    state: str
    attributes: dict[str, Any] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return str(self.attributes.get("friendly_name") or self.entity_id)

    @property
    def domain(self) -> str:
        return self.entity_id.partition(".")[0]


@dataclass(frozen=True)
class Changes:
    """What the subscription just said: the entities as they are now, and those it lost."""

    now: list[Entity]
    gone: list[str]


OnChanges = Callable[[Changes], Awaitable[None]]


class Link:
    """An open, signed-in connection. A dropped one is not reopened: a new `Link` is."""

    def __init__(self, wire: Wire) -> None:
        self._wire = wire
        self._next = 0
        self._waiting: dict[int, asyncio.Future[Any]] = {}
        self._subscribed: int | None = None
        self._told: OnChanges | None = None
        self._entities: dict[str, Entity] = {}  # the chosen ones, as last sent
        self._reading: asyncio.Task[None] | None = None

    @classmethod
    async def open(cls, connect: Connect, address: str, token: Secret) -> Link:
        wire = await connect(address)
        link = cls(wire)
        try:
            await asyncio.wait_for(link._sign_in(token), WAIT)
        except (Closed, TimeoutError, ValueError) as exc:
            await wire.close()
            raise HomeAssistantError("It didn't answer as Home Assistant does.") from exc
        except BaseException:
            await wire.close()
            raise
        link._reading = asyncio.create_task(link._read())
        return link

    @property
    def alive(self) -> bool:
        return self._reading is not None and not self._reading.done()

    async def states(self) -> list[Entity]:
        """Everything the token's user may read, for an admin to choose from."""
        return [
            Entity(str(s["entity_id"]), str(s.get("state")), dict(s.get("attributes") or {}))
            for s in await self._ask("get_states") or []
        ]

    async def subscribe(self, entity_ids: Iterable[str], told: OnChanges) -> None:
        self._told = told
        wanted = sorted(set(entity_ids))
        self._subscribed = self._next + 1  # its first event can come right after the answer
        await self._ask("subscribe_entities", entity_ids=wanted)

    async def ping(self) -> None:
        await self._ask("ping")

    async def tell_vacuum(self, entity_id: str, action: str) -> None:
        """Send a vacuum out to clean, or home."""
        if action not in VACUUM_ACTIONS or not entity_id.startswith("vacuum."):
            raise HomeAssistantError("Themi doesn't send that to Home Assistant.")
        await self._send(
            "call_service", domain="vacuum", service=action, target={"entity_id": entity_id}
        )

    async def close(self) -> None:
        if self._reading is not None:
            self._reading.cancel()
            with suppress(asyncio.CancelledError):
                await self._reading
        await self._wire.close()

    async def _sign_in(self, token: Secret) -> None:
        if (await self._receive()).get("type") != "auth_required":
            raise ValueError("no auth_required")
        await self._wire.send(json.dumps({"type": "auth", "access_token": token.reveal()}))
        answer = (await self._receive()).get("type")
        if answer == "auth_invalid":
            raise TokenRefused("Home Assistant didn't accept the token.")
        if answer != "auth_ok":
            raise ValueError("no auth_ok")

    async def _receive(self) -> dict[str, Any]:
        message = json.loads(await self._wire.recv())
        if not isinstance(message, dict):
            raise ValueError("not a message")
        return message

    async def _ask(self, kind: str, **fields: Any) -> Any:
        if kind not in ALLOWED:
            raise HomeAssistantError("Themi doesn't send that to Home Assistant.")
        return await self._send(kind, **fields)

    async def _send(self, kind: str, **fields: Any) -> Any:
        if not self.alive:
            raise HomeAssistantError("Home Assistant isn't answering.")
        self._next += 1
        answer: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._waiting[self._next] = answer
        number = self._next
        try:
            await self._wire.send(json.dumps({"id": number, "type": kind, **fields}))
            return await asyncio.wait_for(answer, WAIT)
        except (Closed, TimeoutError) as exc:
            raise HomeAssistantError("Home Assistant isn't answering.") from exc
        finally:
            self._waiting.pop(number, None)

    async def _read(self) -> None:
        try:
            while True:
                await self._heard(await self._receive())
        except Closed:
            pass
        except ValueError:
            log.warning("Home Assistant sent something that isn't a message")
        finally:
            for answer in self._waiting.values():
                if not answer.done():
                    answer.set_exception(Closed())

    async def _heard(self, message: dict[str, Any]) -> None:
        kind, number = message.get("type"), message.get("id")
        if kind == "event" and number == self._subscribed:
            await self._changed(message.get("event") or {})
            return
        answer = self._waiting.get(number) if isinstance(number, int) else None
        if answer is None or answer.done():
            return
        if kind == "result" and not message.get("success"):
            why = str((message.get("error") or {}).get("message") or "it gave no reason")
            answer.set_exception(HomeAssistantError(f"Home Assistant said no: {why}"))
        elif kind in ("result", "pong"):
            answer.set_result(message.get("result"))

    async def _changed(self, event: dict[str, Any]) -> None:
        touched: list[str] = []
        for entity_id, full in (event.get("a") or {}).items():
            self._entities[entity_id] = Entity(
                entity_id, str(full.get("s")), dict(full.get("a") or {})
            )
            touched.append(entity_id)
        gone = [str(e) for e in event.get("r") or []]
        for entity_id in gone:
            self._entities.pop(entity_id, None)
        for entity_id, diff in (event.get("c") or {}).items():
            before = self._entities.get(entity_id)
            if before is None:
                continue
            new = diff.get("+") or {}
            left = {
                k: v
                for k, v in before.attributes.items()
                if k not in ((diff.get("-") or {}).get("a") or [])
            }
            self._entities[entity_id] = Entity(
                entity_id, str(new.get("s", before.state)), {**left, **(new.get("a") or {})}
            )
            touched.append(entity_id)
        if self._told is not None:
            now = [self._entities[e] for e in touched if e in self._entities]
            try:
                await self._told(Changes(now, gone))
            except Exception:
                log.exception("Reading what Home Assistant said failed")
