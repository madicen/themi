"""A fake AirLabs (FL1), over `httpx.MockTransport`, in AirLabs' own shapes.

    fake_flights.set("UA1532", dep="ORD", arr="SFO", leaves=..., lands=...)  # a flight
    fake_flights.move("UA1532", minutes=55)    # the estimate slips (and its departure)
    fake_flights.land("UA1532", at=..., gate="72", belt="4")
    fake_flights.cancel("UA1532")
    fake_flights.answer("VA8178", "airlabs_codeshare_bad_times")   # a recorded answer
    fake_flights.fail(times=2)                 # the next two answer 500
    fake_flights.client()                      # an AirLabsClient on the fake
    fake_flights.asked                         # the numbers asked about, in order

A number nobody set answers AirLabs' "not found". The recorded answers in
`tests/fixtures/flights/` are a probe's shapes, with nothing of the family's in them.
Without the `fake_flights` fixture a scenario has no Flights module, so no test reaches
the real AirLabs.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from themi.connectors.flights.airlabs import AirLabsClient
from themi.storage.secrets import Secret

FIXTURES = Path(__file__).parents[1] / "fixtures" / "flights"
URL = "https://airlabs.fake/api/v9"
KEY = "fake-airlabs-key"
AIRPORTS = {  # code: (name, city, country, minutes ahead of UTC in October)
    "SFO": ("San Francisco International Airport", "San Francisco", "US", -420),
    "ORD": ("O'Hare International Airport", "Chicago", "US", -300),
    "HNL": ("Daniel K. Inouye International Airport", "Honolulu", "US", -600),
    "LHR": ("London Heathrow Airport", "London", "GB", 60),
    "HKG": ("Hong Kong International Airport", "Hong Kong", "HK", 480),
    "LAX": ("Los Angeles International Airport", "Los Angeles", "US", -420),
}


def fixture(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text())


def _both(moment: datetime | None, offset: int) -> tuple[str | None, str | None]:
    if moment is None:
        return None, None
    utc = moment.astimezone(UTC)
    return (
        (utc + timedelta(minutes=offset)).strftime("%Y-%m-%d %H:%M"),
        utc.strftime("%Y-%m-%d %H:%M"),
    )


class FakeFlights:
    def __init__(self) -> None:
        self.flights: dict[str, dict[str, Any]] = {}  # number: the AirLabs item
        self.recorded: dict[str, str] = {}  # number: a fixture's name
        self.asked: list[str] = []
        self.calls = 0
        self._fail = 0
        self._fail_status = 500

    # ----- setting it up ---------------------------------------------------------------

    def set(
        self,
        number: str,
        *,
        dep: str,
        arr: str,
        leaves: datetime,
        lands: datetime,
        status: str = "scheduled",
        aircraft: str = "B739",
        operating: str = "",
        dep_gate: str = "",
        arr_terminal: str = "",
        arr_gate: str = "",
        belt: str = "",
    ) -> None:
        """A flight on its schedule: no estimate yet."""
        item: dict[str, Any] = {
            "flight_iata": number,
            "flight_icao": "",
            "cs_flight_iata": operating or None,
            "dep_iata": dep,
            "arr_iata": arr,
            "status": status,
            "aircraft_icao": aircraft,
            "dep_gate": dep_gate or None,
            "arr_terminal": arr_terminal or None,
            "arr_gate": arr_gate or None,
            "arr_baggage": belt or None,
            "hex": "a1b2c3",
            "percent": 0,
        }
        for side, code in (("dep", dep), ("arr", arr)):
            name, city, country, _ = AIRPORTS.get(code, (f"{code} Airport", code, "US", 0))
            item[f"{side}_name"], item[f"{side}_city"], item[f"{side}_country"] = (
                name, city, country,
            )  # fmt: skip
        self.flights[number] = item
        self._times(number, "dep_time", leaves)
        self._times(number, "arr_time", lands)

    def _offset(self, number: str, side: str) -> int:
        code = self.flights[number][f"{side}_iata"]
        return AIRPORTS.get(code, ("", "", "", 0))[3]

    def _times(self, number: str, field: str, moment: datetime | None) -> None:
        item = self.flights[number]
        local, utc = _both(moment, self._offset(number, field[:3]))
        item[field], item[f"{field}_utc"] = local, utc

    def _set_time(self, number: str, side: str, kind: str, moment: datetime | None) -> None:
        item = self.flights[number]
        local, utc = _both(moment, self._offset(number, side))
        item[f"{side}_{kind}"], item[f"{side}_{kind}_utc"] = local, utc

    def scheduled(self, number: str, side: str) -> datetime:
        raw = self.flights[number][f"{side}_time_utc"]
        return datetime.fromisoformat(raw.replace(" ", "T")).replace(tzinfo=UTC)

    def estimate(self, number: str, *, leaves: datetime | None = None,
                 lands: datetime | None = None) -> None:  # fmt: skip
        if leaves is not None:
            self._set_time(number, "dep", "estimated", leaves)
        if lands is not None:
            self._set_time(number, "arr", "estimated", lands)

    def move(self, number: str, *, minutes: int) -> None:
        """Both estimates `minutes` from the schedule (a delay, or early when negative)."""
        step = timedelta(minutes=minutes)
        self.estimate(
            number,
            leaves=self.scheduled(number, "dep") + step,
            lands=self.scheduled(number, "arr") + step,
        )
        self.flights[number]["arr_delayed"] = max(minutes, 0) or None

    def depart(self, number: str, at: datetime | None = None, percent: int = 10) -> None:
        item = self.flights[number]
        item["status"] = "en-route"
        item["percent"] = percent
        self._set_time(number, "dep", "actual", at or self.scheduled(number, "dep"))

    def land(self, number: str, at: datetime, *, gate: str = "", belt: str = "") -> None:
        item = self.flights[number]
        item["status"] = "landed"
        item["percent"] = 100
        item["alt"], item["speed"] = 0, 0  # on the ground
        if not item.get("dep_actual"):
            self._set_time(number, "dep", "actual", self.scheduled(number, "dep"))
        self._set_time(number, "arr", "actual", at)
        self._set_time(number, "arr", "estimated", at)
        if gate:
            item["arr_gate"] = gate
        if belt:
            item["arr_baggage"] = belt

    def gate(self, number: str, *, dep_gate: str = "", arr_gate: str = "",
             belt: str = "") -> None:  # fmt: skip
        item = self.flights[number]
        for key, value in (("dep_gate", dep_gate), ("arr_gate", arr_gate),
                           ("arr_baggage", belt)):  # fmt: skip
            if value:
                item[key] = value

    def cancel(self, number: str) -> None:
        self.flights[number]["status"] = "cancelled"

    def divert(self, number: str) -> None:
        self.flights[number]["status"] = "diverted"

    def answer(self, number: str, name: str) -> None:
        """A recorded answer for `number` (a fixture's file name)."""
        self.recorded[number] = name

    def fail(self, times: int = 1, status: int = 500) -> None:
        self._fail = times
        self._fail_status = status

    # ----- the fake service ------------------------------------------------------------

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.params.get("api_key") != KEY:
            return httpx.Response(200, json=fixture("airlabs_unknown_key"))
        self.calls += 1
        if self._fail:
            self._fail -= 1
            return httpx.Response(self._fail_status, text="error")
        method = request.url.path.rsplit("/", 1)[-1]
        if method == "ping":
            return httpx.Response(200, json={"response": "pong"})
        if method == "flight":
            number = request.url.params.get("flight_iata", "")
            self.asked.append(number)
            if number in self.recorded:
                return httpx.Response(200, json=fixture(self.recorded[number]))
            if number in self.flights:
                return httpx.Response(200, json={"response": dict(self.flights[number])})
            return httpx.Response(200, json=fixture("airlabs_not_found"))
        return httpx.Response(404)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)

    def client(self) -> AirLabsClient:
        return AirLabsClient(Secret(KEY), base_url=URL, transport=self.transport())


@pytest.fixture
def fake_flights() -> FakeFlights:
    return FakeFlights()
