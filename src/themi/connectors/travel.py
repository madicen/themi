"""Where a place is and how long it takes to drive there (K4).

- With a TomTom key (`TOMTOM_API_KEY`, the free plan is plenty): TomTom's geocoder, and its
  router with live traffic, arriving at a given time.
- Without one: OpenStreetMap's Nominatim geocoder (free, one request a second, a named
  User-Agent), and an estimate from the straight-line distance at typical driving speeds.
  `Route.traffic` says which it was, so a message can call it a rough guess.

RS2 (the Route Stops Plan): with a key, a route can go through a waypoint (`via`) and keep its
points, and TomTom's along-route search finds places of a category on those points, each with
the time it adds (`along_route`). Without a key there's no search.

Both are plain HTTP over `httpx`; tests hand in a transport (`tests/fakes/travel.py`).
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import quote

import httpx

from themi.http import tls
from themi.storage.secrets import Secret
from themi.usage import NO_TALLY, Tally

log = logging.getLogger(__name__)

TOMTOM_URL = "https://api.tomtom.com"
NOMINATIM_URL = "https://nominatim.openstreetmap.org"
USER_AGENT = "Themi household assistant (self-hosted; one family)"
TIMEOUT = 20.0
ROAD_FACTOR = 1.35  # roads wind: a straight line is shorter than the drive
TYPICAL_KMH = 45.0  # a mix of town and highway
PARKING_MINUTES = 5


class TravelError(Exception):
    pass


@dataclass(frozen=True)
class Place:
    lat: float
    lon: float


@dataclass(frozen=True)
class Route:
    minutes: int
    traffic: bool  # live traffic (TomTom), or a rough estimate from the distance
    points: tuple[Place, ...] = ()  # RS2: the drive's shape, when asked for (`keep_points`)


@dataclass(frozen=True)
class Station:
    """RS2: a place along a route (a gas station), as TomTom's along-route search gives it.
    `extra_seconds` is the time the detour adds (negative when it's quicker); `hours` the
    opening times it gave for the next week, local to the place, or None when unknown."""

    name: str
    brand: str
    address: str
    place: Place
    extra_seconds: int
    hours: tuple[tuple[datetime, datetime], ...] | None = None

    def open_at(self, when: datetime) -> bool | None:
        """Open at `when` (local, naive), or None when its hours aren't known."""
        if self.hours is None:
            return None
        return any(start <= when < end for start, end in self.hours)


MAX_POINTS = 400  # RS2: route points sent to the search; TomTom states no cap, so stay modest


def distance_km(a: Place, b: Place) -> float:
    """As the crow flies (haversine)."""
    r = 6371.0
    dlat, dlon = math.radians(b.lat - a.lat), math.radians(b.lon - a.lon)
    h = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(a.lat)) * math.cos(math.radians(b.lat)) * math.sin(dlon / 2) ** 2
    )
    return 2 * r * math.asin(math.sqrt(h))


def estimate(a: Place, b: Place) -> Route:
    """A rough drive time from the distance, rounded up to five minutes."""
    minutes = distance_km(a, b) * ROAD_FACTOR / TYPICAL_KMH * 60 + PARKING_MINUTES
    return Route(math.ceil(minutes / 5) * 5, traffic=False)


class TravelClient:
    tally: Tally = NO_TALLY  # UC3: TomTom's requests (the free geocoder isn't counted)

    def __init__(
        self,
        tomtom_key: Secret | None = None,
        *,
        tomtom_url: str = TOMTOM_URL,
        nominatim_url: str = NOMINATIM_URL,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.tomtom_key = tomtom_key
        self.tomtom_url = tomtom_url.rstrip("/")
        self.nominatim_url = nominatim_url.rstrip("/")
        self._transport = transport

    @property
    def live_traffic(self) -> bool:
        return self.tomtom_key is not None

    async def geocode(self, address: str) -> Place | None:
        """The place an address names, or None if it can't be found."""
        if self.tomtom_key is not None:
            body = await self._get(
                f"{self.tomtom_url}/search/2/geocode/{quote(address)}.json",
                {"key": self.tomtom_key.reveal(), "limit": "1"},
            )
            results = body.get("results") or [] if isinstance(body, dict) else []
            if not results:
                return None
            position = results[0].get("position") or {}
            return Place(float(position["lat"]), float(position["lon"]))
        body = await self._get(
            f"{self.nominatim_url}/search", {"q": address, "format": "json", "limit": "1"}
        )
        if not isinstance(body, list) or not body:
            return None
        return Place(float(body[0]["lat"]), float(body[0]["lon"]))

    async def route(
        self, start: Place, end: Place, arrive_at: datetime, *, via: Place | None = None,
        keep_points: bool = False,
    ) -> Route:  # fmt: skip
        """How long the drive takes to arrive at `arrive_at`: with traffic when there's a
        key, else an estimate. RS2: `via` drives through a waypoint (a stop on the way; the
        time at it isn't included); `keep_points` keeps the drive's shape for a search."""
        if self.tomtom_key is None:
            if via is None:
                return estimate(start, end)
            first, second = estimate(start, via), estimate(via, end)
            return Route(first.minutes + second.minutes, traffic=False)
        stops = [start, *([via] if via is not None else []), end]
        params = {
            "key": self.tomtom_key.reveal(),
            "traffic": "true",
            "arriveAt": arrive_at.isoformat(timespec="seconds"),
        }
        if not keep_points:
            params["routeRepresentation"] = "summaryOnly"
        body = await self._get(
            f"{self.tomtom_url}/routing/1/calculateRoute/"
            + ":".join(f"{p.lat},{p.lon}" for p in stops)
            + "/json",
            params,
        )
        if not isinstance(body, dict):
            raise TravelError("TomTom's answer had no route")
        try:
            found = body["routes"][0]
            seconds = int(found["summary"]["travelTimeInSeconds"])
            points = (
                tuple(
                    Place(float(p["latitude"]), float(p["longitude"]))
                    for leg in found.get("legs") or []
                    for p in leg.get("points") or []
                )
                if keep_points
                else ()
            )
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise TravelError("TomTom's answer had no route") from exc
        return Route(math.ceil(seconds / 60), traffic=True, points=points)

    async def along_route(
        self, points: tuple[Place, ...], *, filters: dict[str, str], query: str = "",
        max_detour_seconds: int, limit: int = 10,
    ) -> list[Station]:  # fmt: skip
        """RS2: places along a drive's `points` that match `filters` (TomTom's own, e.g.
        {"fuelSet": "Petrol"}: the docs let the query stay empty with it), adding at most
        `max_detour_seconds`, fewest seconds first. Needs a key."""
        if self.tomtom_key is None:
            raise TravelError("searching along the way needs the TomTom key")
        if len(points) < 2:
            raise TravelError("the drive had no shape to search along")
        body = await self._post(
            f"{self.tomtom_url}/search/2/searchAlongRoute/{quote(query)}.json",
            {
                **filters,
                "key": self.tomtom_key.reveal(),
                "maxDetourTime": str(max(1, min(max_detour_seconds, 3600))),
                "limit": str(max(1, min(limit, 20))),
                "sortBy": "detourTime",
                "spreadingMode": "auto",
                "openingHours": "nextSevenDays",
            },
            {"route": {"points": [{"lat": p.lat, "lon": p.lon} for p in thin(points)]}},
        )
        results = body.get("results") if isinstance(body, dict) else None
        if not isinstance(results, list):
            raise TravelError("TomTom's search answer had no results")
        stations = [s for s in (_station(r) for r in results) if s is not None]
        return sorted(stations, key=lambda s: s.extra_seconds)

    async def _get(self, url: str, params: dict[str, str]) -> object:
        return await self._send(url, params, None)

    async def _post(self, url: str, params: dict[str, str], body: object) -> object:
        return await self._send(url, params, body)

    async def _send(self, url: str, params: dict[str, str], body: object | None) -> object:
        try:
            async with httpx.AsyncClient(
                verify=tls(),
                timeout=TIMEOUT,
                transport=self._transport,
                headers={"User-Agent": USER_AGENT},
            ) as client:
                if body is None:
                    response = await client.get(url, params=params)
                else:
                    response = await client.post(url, params=params, json=body)
        except httpx.HTTPError as exc:
            raise TravelError(f"couldn't reach the map service ({type(exc).__name__})") from exc
        if "tomtom" in url:
            self.tally(response.status_code)
        if response.status_code != 200:
            raise TravelError(f"the map service said {response.status_code}")
        try:
            return response.json()
        except ValueError as exc:
            raise TravelError("the map service's answer wasn't JSON") from exc


def thin(points: tuple[Place, ...], most: int = MAX_POINTS) -> tuple[Place, ...]:
    """At most `most` points, evenly picked, the first and last always kept."""
    if len(points) <= most:
        return points
    step = (len(points) - 1) / (most - 1)
    return tuple(points[round(i * step)] for i in range(most))


def _station(result: object) -> Station | None:
    """One search result, or None when it lacks a name, a place or a detour."""
    if not isinstance(result, dict):
        return None
    try:
        poi = result.get("poi") or {}
        name = str(poi["name"]).strip()
        position = result["position"]
        place = Place(float(position["lat"]), float(position["lon"]))
        extra = int(result["detourTime"])
    except (KeyError, TypeError, ValueError):
        return None
    if not name:
        return None
    brands = [
        str(b.get("name", "")).strip() for b in poi.get("brands") or [] if isinstance(b, dict)
    ]
    address = str((result.get("address") or {}).get("freeformAddress") or "").strip()
    return Station(name, next((b for b in brands if b), ""), address, place, extra, _hours(poi))


def _hours(poi: dict[str, object]) -> tuple[tuple[datetime, datetime], ...] | None:
    found = poi.get("openingHours")
    if not isinstance(found, dict) or not isinstance(found.get("timeRanges"), list):
        return None
    ranges: list[tuple[datetime, datetime]] = []
    for each in found["timeRanges"]:
        try:
            ranges.append((_moment(each["startTime"]), _moment(each["endTime"])))
        except (KeyError, TypeError, ValueError):
            continue
    return tuple(ranges)


def _moment(part: dict[str, object]) -> datetime:
    day = datetime.fromisoformat(str(part["date"]))
    return day.replace(hour=int(str(part["hour"])), minute=int(str(part["minute"])))
