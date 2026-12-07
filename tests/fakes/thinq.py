"""A fake of LG's ThinQ Connect API (30), behind an httpx transport, with a fake MQTT broker.

    fake_thinq.add_device("lg-washer-1", "DEVICE_WASHER", "Washer")
    fake_thinq.set_state("lg-washer-1", "washer_running")  # a payload in tests/fixtures/thinq
    fake_thinq.set_run_state("lg-washer-1", "END")          # or just the run state
    fake_thinq.offline("lg-washer-1")      # the next state read answers 1222
    fake_thinq.limit(times=1)              # the next call answers 1306
    fake_thinq.revoke()                    # the token stops working
    fake_thinq.push(message)               # the broker delivers a message (once connected)
    fake_thinq.add_device("lg-fridge-1", "DEVICE_REFRIGERATOR", "Fridge")  # FX1: the real one's
    fake_thinq.fridge("lg-fridge-1", door="OPEN", water=8)  # change its report
    fake_thinq.push_fridge("lg-fridge-1", {"doorStatus": [...]})  # or push part of one

The token, country and LG's headers are checked on every call, like the real one.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.fakes.snapshot import Snapshots
from themi_home.connectors.thinq import MqttLogin, ThinqConfig
from themi_home.connectors.thinq.client import API_KEY

BASE_URL = "https://thinq.test"
TOKEN = "thinqpat_family_token"
MQTT_HOST = "a3abcd1234-ats.iot.us-west-2.amazonaws.com"
FIXTURES = Path(__file__).parent.parent / "fixtures" / "thinq"
FRIDGE = Path(__file__).parent.parent / "fixtures" / "thinq_fridge"  # FX1: the family's


def fridge_payload(name: str) -> Any:
    """The family's fridge as read on 2026-12-07: "profile" or "state"."""
    return json.loads((FRIDGE / f"{name}.json").read_text())


def payload(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text())


class FakeMqtt:
    def __init__(self, fake: FakeThinq, login: MqttLogin, receive: Callable[[bytes], None]):
        self.fake, self.login, self.receive = fake, login, receive
        self.up = fake.broker_up
        self.closed = False

    def connected(self) -> bool:
        return self.up and not self.closed

    def close(self) -> None:
        self.closed = True


class FakeThinq(Snapshots):
    # D5a: what `make dev` keeps between runs
    SNAPSHOT = (
        "devices",
        "states",
        "profiles",
        "tokens",
        "clients",
        "subscribed",
        "certificates",
        "broker_up",
        "_offline",
    )

    def __init__(self) -> None:
        self.devices: dict[str, dict[str, Any]] = {}
        self.states: dict[str, Any] = {}
        self.profiles: dict[str, Any] = {}  # FX1
        self.controls: list[tuple[str, Any]] = []  # FX5: what was sent, by device
        self.tokens = {TOKEN}
        self.calls: list[str] = []
        self.clients: set[str] = set()
        self.subscribed: set[str] = set()
        self.certificates = 0
        self.connections: list[FakeMqtt] = []
        self.broker_up = True  # new connections come up straight away
        self._offline: set[str] = set()
        self._limited = 0
        self.down = False  # FX6: LG unreachable for every device
        self.transport = httpx.MockTransport(self._handle)

    def config(self, *, pushes: bool = True) -> ThinqConfig:
        return ThinqConfig(BASE_URL, self.transport, self.connect if pushes else None)

    # ----- the test's controls ----------------------------------------------------------

    def add_device(self, device_id: str, kind: str, alias: str, model: str = "WM4000HWA") -> None:
        self.devices[device_id] = {
            "deviceId": device_id,
            "deviceInfo": {"deviceType": kind, "modelName": model, "alias": alias},
        }
        if kind == "DEVICE_REFRIGERATOR":  # FX1: the family's fridge, as read
            self.states[device_id] = fridge_payload("state")
            self.profiles[device_id] = fridge_payload("profile")
            return
        initial = {"DEVICE_WASHER": "washer_power_off", "DEVICE_DRYER": "dryer_initial"}
        self.states[device_id] = payload(initial.get(kind, "dryer_initial"))

    def fridge(
        self,
        device_id: str,
        *,
        door: str | None = None,
        water: int | None = None,
        fresh_air: int | None = None,
        express: bool | None = None,
        set_f: dict[str, int] | None = None,
    ) -> None:
        """FX1: change the fridge's report (the door OPEN or CLOSE, filters' percent left,
        express freeze, a part's set temperature in °F)."""
        state = self.states[device_id]
        if door is not None:
            state["doorStatus"] = [{"doorState": door, "locationName": "MAIN"}]
        if water is not None:
            state["waterFilterInfo"]["waterFilter1RemainPercent"] = water
        if fresh_air is not None:
            state["refrigeration"]["freshAirFilterRemainPercent"] = fresh_air
        if express is not None:
            state["refrigeration"]["expressMode"] = express
        for where, f in (set_f or {}).items():
            for place in state["temperatureInUnits"]:
                if place["locationName"] == where:
                    place["targetTemperatureF"] = f
                    place.pop("targetTemperatureC", None)
        self._offline.discard(device_id)

    def push_fridge(self, device_id: str, report: Any = None, *, code: str = "") -> None:
        """FX1: a status push naming part of the fridge's report, or one of its push codes."""
        if code:
            self.push(
                {
                    "pushType": "DEVICE_PUSH",
                    "deviceId": device_id,
                    "deviceType": "DEVICE_REFRIGERATOR",
                    "pushCode": code,
                }
            )
            return
        self.push(
            {
                "pushType": "DEVICE_STATUS",
                "deviceId": device_id,
                "deviceType": "DEVICE_REFRIGERATOR",
                "report": report,
            }
        )

    def set_state(self, device_id: str, name: str) -> None:
        self.states[device_id] = payload(name)
        self._offline.discard(device_id)

    def set_run_state(self, device_id: str, word: str) -> None:
        kind = self.devices[device_id]["deviceInfo"]["deviceType"]
        state = {"runState": {"currentState": word}}
        self.states[device_id] = (
            [{"location": {"locationName": "MAIN"}, **state}]
            if (kind == "DEVICE_WASHER")
            else state
        )
        self._offline.discard(device_id)

    def offline(self, device_id: str) -> None:
        self._offline.add(device_id)

    def limit(self, times: int = 1) -> None:
        self._limited += times

    def revoke(self) -> None:
        self.tokens.clear()

    def push(self, message: dict[str, Any]) -> None:
        """The broker hands a message to every open connection."""
        live = [c for c in self.connections if c.connected()]
        assert live, "nothing is connected to the fake broker"
        for connection in live:
            connection.receive(json.dumps(message).encode())

    def push_state(self, device_id: str, word: str) -> None:
        kind = self.devices[device_id]["deviceInfo"]["deviceType"]
        self.push(
            {
                "pushType": "DEVICE_STATUS",
                "deviceId": device_id,
                "deviceType": kind,
                "report": [
                    {"location": {"locationName": "MAIN"}, "runState": {"currentState": word}}
                ]
                if kind == "DEVICE_WASHER"
                else {"runState": {"currentState": word}},
            }
        )

    async def connect(self, login: MqttLogin, receive: Callable[[bytes], None]) -> FakeMqtt:
        assert login.host == MQTT_HOST
        assert login.client_id in self.clients
        assert "BEGIN PRIVATE KEY" in login.private_key.reveal()
        connection = FakeMqtt(self, login, receive)
        self.connections.append(connection)
        return connection

    def _control(self, device_id: str, body: Any, headers: Any) -> httpx.Response:
        """FX5: the fridge takes a control, as its state; recorded in `controls`."""
        if device_id not in self.devices:
            return _error(404, "1205", "Not exist device")
        if device_id in self._offline:
            return _error(400, "1222", "Not connected device")
        assert headers.get("x-conditional-control") == "true"
        self.controls.append((device_id, body))
        state = self.states[device_id]
        if "refrigeration" in body:
            state["refrigeration"].update(body["refrigeration"])
        elif "temperatureInUnits" in body:
            change = body["temperatureInUnits"]
            where = change["locationName"]
            if "targetTemperatureF" in change:  # the fridge keeps both, as LG's does
                f = change["targetTemperatureF"]
                c = round((f - 32) * 5 / 9)
            else:
                c = change["targetTemperatureC"]
                f = round(c * 9 / 5 + 32)
            for place in state["temperatureInUnits"]:
                if place["locationName"] == where:
                    place.update(targetTemperatureF=f, targetTemperatureC=c)
            for place in state.get("temperature", []):
                if place["locationName"] == where:
                    place["targetTemperature"] = f if place["unit"] == "F" else c
        else:
            return _error(400, "2201", "Invalid command")
        return _ok({})

    # ----- the wire ---------------------------------------------------------------------

    def _handle(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        self.calls.append(f"{method} {path}")
        headers = request.headers
        if headers.get("x-api-key") != API_KEY or not headers.get("x-message-id"):
            return _error(400, "1216", "Incorrect header")
        if headers.get("x-country") != "US":
            return _error(400, "1307", "Not supported country")
        if self.down:
            return _error(503, "", "Service unavailable")
        if self._limited:
            self._limited -= 1
            return _error(429, "1306", "Exceeded API calls")
        if headers.get("Authorization", "").removeprefix("Bearer ") not in self.tokens:
            return _error(401, "1218", "Invalid token")
        client_id = headers.get("x-client-id", "")
        body = json.loads(request.content) if request.content else None
        parts = path.strip("/").split("/")
        if (method, path) == ("GET", "/devices"):
            return _ok(list(self.devices.values()))
        if method == "GET" and len(parts) == 3 and parts[0] == "devices" and parts[2] == "state":
            device_id = parts[1]
            if device_id not in self.devices:
                return _error(404, "1205", "Not exist device")
            if device_id in self._offline:
                return _error(400, "1222", "Not connected device")
            return _ok(self.states[device_id])
        if method == "GET" and len(parts) == 3 and parts[0] == "devices" and parts[2] == "profile":
            if parts[1] not in self.profiles:
                return _error(404, "1205", "Not exist device")
            return _ok(self.profiles[parts[1]])
        if method == "POST" and len(parts) == 3 and parts[0] == "devices" and parts[2] == "control":
            return self._control(parts[1], body, headers)
        if (method, path) == ("POST", "/client"):
            assert body and body["type"] == "MQTT"
            self.clients.add(client_id)
            return _ok({})
        if (method, path) == ("POST", "/client/certificate"):
            assert client_id in self.clients and body and body["csr"]
            self.certificates += 1
            pem = "-----BEGIN CERTIFICATE-----\nfake\n-----END CERTIFICATE-----\n"
            topic = f"app/clients/{client_id}/push"
            return _ok({"result": {"certificatePem": pem, "subscriptions": [topic]}})
        if (method, path) == ("GET", "/route"):
            return _ok({"apiServer": BASE_URL, "mqttServer": f"mqtts://{MQTT_HOST}:8883"})
        if method == "POST" and len(parts) == 3 and parts[0] in ("push", "event"):
            key = f"{parts[0]}:{parts[1]}"
            if key in self.subscribed:
                return _error(400, "1207", "Already subscribed push")
            self.subscribed.add(key)
            return _ok({})
        return _error(404, "1000", "Bad request")


def _ok(response: Any) -> httpx.Response:
    message_id = secrets.token_urlsafe(16)
    return httpx.Response(200, json={"messageId": message_id, "response": response})


def _error(status: int, code: str, message: str) -> httpx.Response:
    return httpx.Response(status, json={"error": {"code": code, "message": message}})


@pytest.fixture
def fake_thinq() -> FakeThinq:
    return FakeThinq()
