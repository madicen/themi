"""FL9: adsb.lol, the plane's live position in the last half-hour (api.adsb.lol; its
OpenAPI document and docs read 23 December 2026).

- One plane: GET /v2/hex/{icao_hex}, by the 24-bit address AirLabs gives (`hex`). The answer
  is readsb's: `ac`, one entry per plane, each with `hex`, `flight`, `lat`, `lon`,
  `alt_baro` (feet, or "ground" on the surface), `gs` (knots), `seen_pos` (seconds since the
  position). Any field may be missing.
- No key: 500 requests a day per IP, in a 24-hour bucket from the Unix epoch; over it, HTTP
  429 with Retry-After. A key (`x-api-key`) raises it; adsb.lol says keys may be required
  later.
- The data is under the ODbL 1.0: wherever Themi shows it, it says it came from adsb.lol.

Only the plane's address leaves the house, never a name or a flight's people.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from themi.connectors.flights import FlightError
from themi.connectors.flights.airlabs import USER_AGENT
from themi.http import tls
from themi.storage.secrets import Secret
from themi.usage import NO_TALLY, Tally

ADSB_URL = "https://api.adsb.lol"
TIMEOUT = 10.0
DAY_LIMIT = 500  # keyless, per IP per day
ATTRIBUTION = "Positions from adsb.lol, under the Open Database License (ODbL 1.0)"


@dataclass(frozen=True)
class Position:
    hex: str
    lat: float | None
    lon: float | None
    alt_ft: int | None  # None on the ground (or unknown: see `on_ground`)
    on_ground: bool
    speed_kt: float | None
    seen_pos: float | None  # seconds since the position


def _number(raw: object) -> float | None:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    return float(raw)


def position_from(item: dict[str, Any]) -> Position:
    alt = item.get("alt_baro")
    on_ground = alt == "ground"
    feet = _number(alt)
    return Position(
        hex=str(item.get("hex") or "").lower().lstrip("~")[:6],
        lat=_number(item.get("lat")),
        lon=_number(item.get("lon")),
        alt_ft=None if on_ground or feet is None else round(feet),
        on_ground=on_ground,
        speed_kt=_number(item.get("gs")),
        seen_pos=_number(item.get("seen_pos")),
    )


class AdsbClient:
    """adsb.lol's lookups by address. `tally` counts each call on the usage card."""

    name = "adsb.lol"

    def __init__(
        self,
        *,
        base_url: str = ADSB_URL,
        api_key: Secret | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.transport = transport
        self.tally: Tally = NO_TALLY

    async def position(self, hex_code: str) -> Position | None:
        """The plane's position now, or None when no receiver hears it."""
        code = hex_code.strip().lower()
        if len(code) != 6 or any(c not in "0123456789abcdef" for c in code):
            raise FlightError(f"adsb.lol: '{hex_code}' isn't a plane's address")
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if self.api_key is not None:
            headers["x-api-key"] = self.api_key.reveal()
        try:
            async with httpx.AsyncClient(
                transport=self.transport, timeout=TIMEOUT, verify=tls(), headers=headers
            ) as client:
                response = await client.get(f"{self.base_url}/v2/hex/{code}")
        except httpx.HTTPError as exc:
            raise FlightError(f"adsb.lol: {type(exc).__name__}") from exc
        self.tally(response.status_code)
        if response.status_code == 429:
            raise FlightError("adsb.lol: the day's requests are used up")
        if response.status_code != 200:
            raise FlightError(f"adsb.lol: HTTP {response.status_code}")
        try:
            body = response.json()
        except ValueError as exc:
            raise FlightError("adsb.lol: an answer that isn't JSON") from exc
        planes = body.get("ac") if isinstance(body, dict) else None
        if not isinstance(planes, list):
            raise FlightError("adsb.lol: an answer of the wrong shape")
        found = [p for p in planes if isinstance(p, dict)]
        return position_from(found[0]) if found else None
