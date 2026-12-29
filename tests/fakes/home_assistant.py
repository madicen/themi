"""A fake Home Assistant (IN17a), speaking its WebSocket API in memory, as
https://contributors.home-assistant.io/core/internals/websocket-api/ has it (2026-12-29).

    fake_home_assistant.set("sensor.washer_state", "idle", friendly_name="Washer state")
    fake_home_assistant.set("sensor.washer_state", "run")   # tells whoever subscribed
    fake_home_assistant.remove("sensor.washer_state")       # gone, or renamed
    fake_home_assistant.restart()        # drops every connection; states are unavailable
    fake_home_assistant.back()           # the devices answer again
    fake_home_assistant.drop()           # the network drops the connection
    fake_home_assistant.down = True      # nobody answers at the address
    fake_home_assistant.refuses = "..."  # an action fails (IN17b); `acted` has each
    fake_home_assistant.token = "new"    # the old one no longer works

`asked` has every message it was sent but the token's.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from tests.fakes.snapshot import Snapshots
from themi_home.connectors.homeassistant.link import Closed, HomeAssistantError

ADDRESS = "http://homeassistant.local:8123"
TOKEN = "ha-long-lived-token"
VERSION = "2026.12.0"


class FakeWire:
    def __init__(self, fake: FakeHomeAssistant) -> None:
        self.fake = fake
        self.out: asyncio.Queue[str | None] = asyncio.Queue()
        self.signed_in = False
        self.ended = False
        self.subscription: tuple[int, set[str]] | None = None
        self.say({"type": "auth_required", "ha_version": VERSION})

    # ----- what Themi has of it (`link.Wire`)

    async def send(self, message: str) -> None:
        if self.ended:
            raise Closed
        said = json.loads(message)
        if not self.signed_in:
            assert said["type"] == "auth"
            self.signed_in = said["access_token"] == self.fake.token
            if self.signed_in:
                self.say({"type": "auth_ok", "ha_version": VERSION})
            else:
                self.say({"type": "auth_invalid", "message": "Invalid access token"})
                self.end()
            return
        self.fake.asked.append(said)
        self._answer(said)

    async def recv(self) -> str:
        message = await self.out.get()
        if message is None:
            self.out.put_nowait(None)
            raise Closed
        return message

    async def close(self) -> None:
        self.end()

    # ----- its side

    def say(self, message: dict[str, Any]) -> None:
        self.out.put_nowait(json.dumps(message))

    def end(self) -> None:
        self.ended = True
        self.out.put_nowait(None)

    def event(self, event: dict[str, Any]) -> None:
        if self.subscription is not None and not self.ended:
            self.say({"id": self.subscription[0], "type": "event", "event": event})

    def _answer(self, said: dict[str, Any]) -> None:
        number, kind = said["id"], said["type"]
        result: Any = None
        if kind == "ping":
            self.say({"id": number, "type": "pong"})
            return
        if kind == "get_states":
            result = [
                {"entity_id": e, "state": s, "attributes": a}
                for e, (s, a) in self.fake.states.items()
            ]
        elif kind == "subscribe_entities":
            self.subscription = (number, set(said["entity_ids"]))
        elif kind == "call_service":
            refused = self.fake.act(said)
            if refused is not None:
                error = {"code": "home_assistant_error", "message": refused}
                self.say({"id": number, "type": "result", "success": False, "error": error})
                return
            result = {"context": {"id": "ctx", "parent_id": None, "user_id": "themi"}}
        else:
            error = {"code": "unknown_command", "message": "Unknown command."}
            self.say({"id": number, "type": "result", "success": False, "error": error})
            return
        self.say({"id": number, "type": "result", "success": True, "result": result})
        if kind == "subscribe_entities":
            wanted = [e for e in self.fake.states if e in said["entity_ids"]]
            self.event({"a": {e: self.fake.compressed(e) for e in wanted}})


class FakeHomeAssistant(Snapshots):
    SNAPSHOT = ("states", "token")

    def __init__(self) -> None:
        self.token = TOKEN
        self.states: dict[str, tuple[str, dict[str, Any]]] = {}
        self.down = False
        self.addresses: list[str] = []  # each connection's
        self.wires: list[FakeWire] = []
        self.asked: list[dict[str, Any]] = []
        self.acted: list[tuple[str, str, str]] = []  # IN17b: (domain, service, entity)
        self.refuses = ""  # an action fails, with these words

    def act(self, said: dict[str, Any]) -> str | None:
        """`call_service`; the words of a refusal. The vacuum's two are all anyone may ask."""
        entity_id = said["target"]["entity_id"]
        self.acted.append((said["domain"], said["service"], entity_id))
        if self.refuses:
            return self.refuses
        now = {"start": "cleaning", "return_to_base": "returning"}[said["service"]]
        self.set(entity_id, now)
        return None

    async def connect(self, address: str) -> FakeWire:
        """`link.Connect`."""
        self.addresses.append(address)
        if self.down:
            raise HomeAssistantError("Home Assistant couldn't be reached at that address.")
        self.wires.append(FakeWire(self))
        return self.wires[-1]

    # ----- the test's controls ------------------------------

    def set(self, entity_id: str, state: str, **attributes: Any) -> None:
        """A new entity, or a change, sent as Home Assistant does: only what changed."""
        new = entity_id not in self.states
        before = self.states.get(entity_id, ("", {}))[1]
        self.states[entity_id] = (state, {**before, **attributes})
        for wire in self.wires:
            if wire.subscription is None or entity_id not in wire.subscription[1]:
                continue
            if new:
                wire.event({"a": {entity_id: self.compressed(entity_id)}})
            else:
                change = {"s": state, "lc": 1.0, **({"a": attributes} if attributes else {})}
                wire.event({"c": {entity_id: {"+": change}}})

    def remove(self, entity_id: str) -> None:
        del self.states[entity_id]
        for wire in self.wires:
            if wire.subscription is not None and entity_id in wire.subscription[1]:
                wire.event({"r": [entity_id]})

    def compressed(self, entity_id: str) -> dict[str, Any]:
        state, attributes = self.states[entity_id]
        return {"s": state, "a": attributes, "c": "ctx", "lc": 1.0}

    def drop(self) -> None:
        for wire in self.wires:
            wire.end()

    def restart(self) -> None:
        self.drop()
        self._before = dict(self.states)
        self.states = {e: ("unavailable", {}) for e in self.states}

    def back(self) -> None:
        for entity_id, (state, attributes) in self._before.items():
            self.set(entity_id, state, **attributes)

    def open_wires(self) -> list[FakeWire]:
        return [w for w in self.wires if not w.ended]


async def settle() -> None:
    """Let what was just said be read."""
    for _ in range(300):
        await asyncio.sleep(0)


@pytest.fixture
def fake_home_assistant() -> FakeHomeAssistant:
    return FakeHomeAssistant()
