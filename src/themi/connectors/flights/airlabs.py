"""FL1: AirLabs' flight API, v9 (airlabs.co/docs/flight; the shapes are from a probe with a
free key on 2026-12-22, kept in `tests/fixtures/flights/`).

- One flight: GET /api/v9/flight?flight_iata=UA1532&api_key=... The answer's `response` is
  the operation of that number nearest now (live, scheduled or landed): there's no date to
  ask for, so the caller checks the day.
- F112a: a number can be several legs a day (UA 2199: LAX to SFO, then SFO to DEN), and
  `flight` gives only the nearest one, whatever `dep_iata` it's sent. `routes` gives every leg
  as it usually runs; `schedules` with `dep_iata` gives one leg, in the hours around now.
- The free key: 1,000 calls a month, 2,500 an hour, 250 a minute; no card.

Times come both local and UTC; only the `_utc` ones are read. AirLabs' Cloudflare refuses
Python's default user agent (error 1010), so the client sends Themi's generic one, as the
travel connector does: nothing about the family leaves the house. The key rides in the URL;
the log redaction takes `api_key=` out.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, time
from typing import Any

import httpx

from themi.connectors.flights import FlightError, Reading, Route, Status
from themi.http import tls
from themi.storage.secrets import Secret
from themi.usage import NO_TALLY, Tally

log = logging.getLogger(__name__)

AIRLABS_URL = "https://airlabs.co/api/v9"
USER_AGENT = "Themi household assistant (self-hosted; one family)"
TIMEOUT = 20.0
STATUSES: dict[str, Status] = {
    "scheduled": "scheduled",
    "active": "departed",
    "en-route": "departed",
    "landed": "landed",
    "cancelled": "cancelled",
    "canceled": "cancelled",
    "diverted": "diverted",
    "incident": "unknown",
}
LONGEST = 40  # characters of any text field kept: a gate, a belt, a name


def _utc(raw: object) -> datetime | None:
    """AirLabs' "2026-12-23 14:54" (UTC) as an aware datetime, or None."""
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        moment = datetime.fromisoformat(text.replace(" ", "T"))
    except ValueError:
        return None
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def _text(raw: object) -> str:
    """A short field as plain text: outside text, never longer than LONGEST."""
    return " ".join(str(raw or "").split())[:LONGEST]


def _int(raw: object) -> int | None:
    try:
        return round(float(str(raw)))
    except (TypeError, ValueError):
        return None


def _float(raw: object) -> float | None:
    try:
        return float(str(raw))
    except (TypeError, ValueError):
        return None


def _offset(local: object, utc: object) -> int | None:
    """Minutes the airport's clock is ahead of UTC, from the same time both ways."""
    a, b = _utc(local), _utc(utc)
    return round((a - b).total_seconds() / 60) if a and b else None


def reading_from(item: dict[str, Any]) -> Reading:
    """One of AirLabs' flights (`flight`'s response, or a `schedules` row) as a Reading."""
    number = _text(item.get("flight_iata")).replace(" ", "").upper()
    operating = _text(item.get("cs_flight_iata")).replace(" ", "").upper()
    raw_status = _text(item.get("status")).lower()
    status = STATUSES.get(raw_status, "unknown")
    if raw_status and raw_status not in STATUSES:
        log.info("AirLabs gave a status Themi doesn't know: %r", raw_status)
    updated = item.get("updated")
    read_at = (
        datetime.fromtimestamp(float(updated), UTC)
        if isinstance(updated, (int, float)) and updated > 0
        else None
    )
    return Reading(
        number=number,
        operating=operating if operating != number else "",
        status=status,
        dep_iata=_text(item.get("dep_iata")).upper(),
        arr_iata=_text(item.get("arr_iata")).upper(),
        dep_country=_text(item.get("dep_country")).upper(),
        arr_country=_text(item.get("arr_country")).upper(),
        dep_name=_text(item.get("dep_name")),
        arr_name=_text(item.get("arr_name")),
        dep_city=_text(item.get("dep_city")),
        arr_city=_text(item.get("arr_city")),
        scheduled_dep=_utc(item.get("dep_time_utc")),
        estimated_dep=_utc(item.get("dep_estimated_utc")),
        actual_dep=_utc(item.get("dep_actual_utc")),
        scheduled_arr=_utc(item.get("arr_time_utc")),
        estimated_arr=_utc(item.get("arr_estimated_utc")),
        actual_arr=_utc(item.get("arr_actual_utc")),
        dep_terminal=_text(item.get("dep_terminal")),
        dep_gate=_text(item.get("dep_gate")),
        arr_terminal=_text(item.get("arr_terminal")),
        arr_gate=_text(item.get("arr_gate")),
        arr_baggage=_text(item.get("arr_baggage")),
        percent=_int(item.get("percent")),
        aircraft=_text(item.get("aircraft_icao")).upper(),
        hex=_text(item.get("hex")).lower(),
        lat=_float(item.get("lat")),
        lng=_float(item.get("lng")),
        alt=_int(item.get("alt")),
        speed=_int(item.get("speed")),
        read_at=read_at,
        dep_offset=_offset(item.get("dep_time"), item.get("dep_time_utc")),
        arr_offset=_offset(item.get("arr_time"), item.get("arr_time_utc")),
    )


WEEKDAYS = {d: i for i, d in enumerate(("mon", "tue", "wed", "thu", "fri", "sat", "sun"))}
DAY_MINUTES = 24 * 60


def _clock(raw: object) -> int | None:
    """ "14:25" as minutes past midnight."""
    try:
        found = time.fromisoformat(str(raw or "").strip())
    except ValueError:
        return None
    return found.hour * 60 + found.minute


def _ahead(local: int, utc: int) -> int:
    """Minutes a clock is ahead of UTC, from the same moment on both (no dates)."""
    apart = (local - utc) % DAY_MINUTES
    return apart - DAY_MINUTES if apart >= 14 * 60 else apart


def route_from(item: dict[str, Any]) -> Route | None:
    """F112a: one of AirLabs' `routes` rows, or None when it lacks its airports or times."""
    dep, arr = _text(item.get("dep_iata")).upper(), _text(item.get("arr_iata")).upper()
    leaves, leaves_utc = _clock(item.get("dep_time")), _clock(item.get("dep_time_utc"))
    lands, lands_utc = _clock(item.get("arr_time")), _clock(item.get("arr_time_utc"))
    if not dep or not arr or None in (leaves, leaves_utc, lands, lands_utc):
        return None
    assert leaves is not None and leaves_utc is not None
    assert lands is not None and lands_utc is not None
    days = item.get("days")
    return Route(
        dep_iata=dep,
        arr_iata=arr,
        leaves=time(leaves // 60, leaves % 60),
        minutes=_int(item.get("duration")) or (lands_utc - leaves_utc) % DAY_MINUTES,
        dep_offset=_ahead(leaves, leaves_utc),
        arr_offset=_ahead(lands, lands_utc),
        days=frozenset(WEEKDAYS[d] for d in days if d in WEEKDAYS)
        if isinstance(days, list)
        else frozenset(),
    )


class AirLabsClient:
    """The free key's flight lookups. `tally` counts each call on the usage card (set by the
    module)."""

    name = "airlabs"

    def __init__(
        self,
        api_key: Secret,
        *,
        base_url: str = AIRLABS_URL,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.transport = transport
        self.tally: Tally = NO_TALLY

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=self.transport,
            timeout=TIMEOUT,
            verify=tls(),
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )

    async def _get(self, method: str, **params: str) -> Any:
        try:
            async with self._client() as client:
                response = await client.get(
                    f"{self.base_url}/{method}",
                    params={**params, "api_key": self.api_key.reveal()},
                )
        except httpx.HTTPError as exc:
            raise FlightError(f"AirLabs: {type(exc).__name__}") from exc
        self.tally(response.status_code)
        if response.status_code in (401, 403):
            raise FlightError(f"AirLabs refused the request (HTTP {response.status_code})")
        if response.status_code != 200:
            raise FlightError(f"AirLabs: HTTP {response.status_code}")
        try:
            body = response.json()
        except ValueError as exc:
            raise FlightError("AirLabs: an answer that isn't JSON") from exc
        if not isinstance(body, dict):
            raise FlightError("AirLabs: an answer of the wrong shape")
        return body

    async def flight(self, number: str) -> Reading | None:
        body = await self._get("flight", flight_iata=number)
        error = body.get("error")
        if isinstance(error, dict):
            code = str(error.get("code") or "")
            if "not_found" in code:
                return None
            raise FlightError(f"AirLabs: {_text(error.get('message') or code)}")
        found = body.get("response")
        if not isinstance(found, dict) or not found.get("flight_iata"):
            return None
        return reading_from(found)

    async def _rows(self, method: str, **params: str) -> list[dict[str, Any]]:
        body = await self._get(method, **params)
        error = body.get("error")
        if isinstance(error, dict):
            code = str(error.get("code") or "")
            if "not_found" in code:
                return []
            raise FlightError(f"AirLabs: {_text(error.get('message') or code)}")
        found = body.get("response")
        return [r for r in found if isinstance(r, dict)] if isinstance(found, list) else []

    async def routes(self, number: str) -> list[Route]:
        rows = await self._rows("routes", flight_iata=number)
        return [r for row in rows if (r := route_from(row)) is not None]

    async def scheduled(self, number: str, dep: str) -> list[Reading]:
        rows = await self._rows("schedules", flight_iata=number, dep_iata=dep)
        return [reading_from(row) for row in rows if row.get("flight_iata")]

    async def check(self) -> None:
        body = await self._get("ping")
        error = body.get("error")
        if isinstance(error, dict):
            raise FlightError(f"AirLabs: {_text(error.get('message') or error.get('code'))}")
