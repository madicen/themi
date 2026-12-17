"""Where a place is and how long it takes to drive there (K4).

- With a TomTom key (`TOMTOM_API_KEY`, the free plan is plenty): TomTom's geocoder, and its
  router with live traffic, arriving at a given time.
- Without one: OpenStreetMap's Nominatim geocoder (free, one request a second, a named
  User-Agent), and an estimate from the straight-line distance at typical driving speeds.
  `Route.traffic` says which it was, so a message can call it a rough guess.

RS2 (the Route Stops Plan): with a key, a route can go through a waypoint (`via`) and keep its
points, and TomTom's along-route search finds places of a category on those points, each with
the time it adds (`along_route`). Without a key there's no search.

PW3 (the Parking and Walk-in Plan): parking lots and garages near a place (`parking_near`):
TomTom's nearby search with a key, else (or when it finds none) OpenStreetMap's Overpass API
(free, no key, fair use), and `walk_guess`, the minutes from the nearest one to the door.

Both are plain HTTP over `httpx`; tests hand in a transport (`tests/fakes/travel.py`).
"""

from __future__ import annotations

import logging
import math
import re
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
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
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

# PW3: TomTom's ids for "parking garage" and "open parking area" (also "parking lot"). From a
# third-party list of TomTom's categories: TomTom's own pages give only the names
# (PARKING_GARAGE, OPEN_PARKING_AREA), which are what a result is read by; the live test
# checks these ids against TomTom's poiCategories.
PARKING_CATEGORIES = {"7313": "PARKING_GARAGE", "7369": "OPEN_PARKING_AREA"}
PARKING_RADIUS_M = 800
# F82c (bug #331): a lot further than this from the door, in a straight line, isn't where
# anyone parks for it (a house on a residential street, a lot 590 m away): it counts as no
# lot found, and the person's default applies, as the plan says for nothing found.
STREET_PARK_M = 400
WALK_M_PER_MIN = 75.0  # an easy walking pace
STREET_FACTOR = 1.3  # the walk follows streets, not a straight line
PARK_LOT_MINUTES, PARK_GARAGE_MINUTES = 2, 4  # finding a space; ramps, levels and the lift
MOST_WALK_IN = 20


@dataclass(frozen=True)
class Lot:
    """PW3: somewhere to park near a place."""

    name: str
    place: Place
    garage: bool


def walk_guess(door: Place, lots: list[Lot]) -> tuple[int, str] | None:
    """PW3: minutes from parking at the nearest lot to the door, and a few words on where;
    None with no lot, or none within `STREET_PARK_M` (F82c). The walk is the straight line
    times `STREET_FACTOR`, at an easy pace, plus the minutes to park; rounded up, at most
    `MOST_WALK_IN`."""
    if not lots:
        return None
    lot = min(lots, key=lambda each: distance_km(door, each.place))
    if distance_km(door, lot.place) * 1000 > STREET_PARK_M:  # F82c
        return None
    metres = distance_km(door, lot.place) * 1000 * STREET_FACTOR
    park = PARK_GARAGE_MINUTES if lot.garage else PARK_LOT_MINUTES
    minutes = min(math.ceil(metres / WALK_M_PER_MIN) + park, MOST_WALK_IN)
    kind = "garage" if lot.garage else "lot"
    called = f"{lot.name} ({kind})" if lot.name else f"a {kind}"
    return minutes, f"{called}, about {round(metres / 10) * 10} m walk"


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


@dataclass(frozen=True)
class Spot:
    """F101d: a shop, office or other named place near home."""

    name: str
    address: str  # "570 N Shoreline Blvd, Mountain View, CA 94043"
    place: Place
    brand: str = ""

    @property
    def street(self) -> str:
        return self.address.split(",")[0].strip()


def _plain_words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower().replace("'", "").replace("\u2019", ""))


def named_like(spots: list[Spot], query: str, near: Place) -> list[Spot]:
    """F101d: the ones that are what was named, nearest first, one for each address. Those
    with exactly that name, when there are any ("Safeway", not "Safeway Pharmacy"); else the
    brand's ("Costco"); else, for a name of two words or more, those with all of them."""
    want = _plain_words(query)
    tests = (
        lambda s: _plain_words(s.name) == want,
        lambda s: _plain_words(s.brand) == want,
        lambda s: len(want) > 1 and set(want) <= set(_plain_words(s.name)),
    )
    for test in tests:
        fits = sorted((s for s in spots if test(s)), key=lambda s: distance_km(near, s.place))
        if fits:
            return list({s.address.lower(): s for s in reversed(fits)}.values())[::-1]
    return []


class TravelClient:
    tally: Tally = NO_TALLY  # UC3: TomTom's requests (the free geocoder isn't counted)

    def __init__(
        self,
        tomtom_key: Secret | None = None,
        *,
        tomtom_url: str = TOMTOM_URL,
        nominatim_url: str = NOMINATIM_URL,
        overpass_url: str = OVERPASS_URL,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.tomtom_key = tomtom_key
        self.tomtom_url = tomtom_url.rstrip("/")
        self.nominatim_url = nominatim_url.rstrip("/")
        self.overpass_url = overpass_url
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

    async def near(self, name: str, home: Place, radius_km: float) -> list[Spot]:
        """F101d (bug #350): the places called `name` within `radius_km` of home, nearest
        first: TomTom's search with a key, else Nominatim kept to the same area."""
        if self.tomtom_key is not None:
            body = await self._get(
                f"{self.tomtom_url}/search/2/search/{quote(name, safe='')}.json",
                {
                    "key": self.tomtom_key.reveal(),
                    "lat": f"{home.lat}",
                    "lon": f"{home.lon}",
                    "radius": str(round(radius_km * 1000)),
                    "limit": "20",
                    "idxSet": "POI",
                },
            )
            results = body.get("results") if isinstance(body, dict) else None
            found = [spot for spot in map(_tomtom_spot, results or []) if spot is not None]
        else:
            up = radius_km / 111.0
            across = up / max(0.1, math.cos(math.radians(home.lat)))
            body = await self._get(
                f"{self.nominatim_url}/search",
                {
                    "q": name,
                    "format": "jsonv2",
                    "limit": "20",
                    "extratags": "1",
                    "bounded": "1",
                    "viewbox": f"{home.lon - across:.4f},{home.lat + up:.4f},"
                    f"{home.lon + across:.4f},{home.lat - up:.4f}",
                },
            )
            rows = body if isinstance(body, list) else []
            found = [spot for spot in map(_osm_spot, rows) if spot is not None]
        within = [s for s in found if distance_km(home, s.place) <= radius_km]
        return named_like(within, name, home)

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

    async def parking_near(self, place: Place, radius_m: int = PARKING_RADIUS_M) -> list[Lot]:
        """PW3: parking lots and garages within `radius_m` of `place`: TomTom's nearby search
        with a key; OpenStreetMap's (Overpass) without one, or when TomTom finds none."""
        if self.tomtom_key is not None:
            body = await self._get(
                f"{self.tomtom_url}/search/2/nearbySearch/.json",
                {
                    "key": self.tomtom_key.reveal(),
                    "lat": f"{place.lat}",
                    "lon": f"{place.lon}",
                    "radius": str(radius_m),
                    "limit": "10",
                    "categorySet": ",".join(PARKING_CATEGORIES),
                },
            )
            results = body.get("results") if isinstance(body, dict) else None
            found = [lot for lot in map(_tomtom_lot, results or []) if lot is not None]
            if found:
                return found
        query = (
            f"[out:json][timeout:15];nwr(around:{radius_m},{place.lat},{place.lon})"
            "[amenity=parking];out center 20;"
        )
        body = await self._get(self.overpass_url, {"data": query})
        elements = body.get("elements") if isinstance(body, dict) else None
        return [lot for lot in map(_osm_lot, elements or []) if lot is not None]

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


def _tomtom_spot(result: object) -> Spot | None:
    """F101d: one search result with a name and an address, or None."""
    if not isinstance(result, dict):
        return None
    try:
        poi, position = result["poi"], result["position"]
        place = Place(float(position["lat"]), float(position["lon"]))
        name = str(poi["name"]).strip()
    except (KeyError, TypeError, ValueError):
        return None
    address = str((result.get("address") or {}).get("freeformAddress") or "").strip()
    brands = [str(b.get("name", "")) for b in poi.get("brands") or [] if isinstance(b, dict)]
    return Spot(name, address, place, brands[0] if brands else "") if name and address else None


def _osm_spot(row: object) -> Spot | None:
    """F101d: one of Nominatim's, its address from the display name ("Safeway, 570, North
    Shoreline Boulevard, Mountain View, ...")."""
    if not isinstance(row, dict):
        return None
    try:
        place = Place(float(row["lat"]), float(row["lon"]))
    except (KeyError, TypeError, ValueError):
        return None
    parts = [p.strip() for p in str(row.get("display_name") or "").split(",") if p.strip()]
    name = str(row.get("name") or "").strip()
    if not name or len(parts) < 2:
        return None
    rest = parts[1:] if parts[0] == name else parts
    if len(rest) > 1 and re.fullmatch(r"\d+[A-Za-z]?", rest[0]):  # the number, then the street
        rest = [f"{rest[0]} {rest[1]}", *rest[2:]]
    brand = str((row.get("extratags") or {}).get("brand") or "")
    return Spot(name, ", ".join(rest[:3]), place, brand)


def _tomtom_lot(result: object) -> Lot | None:
    """PW3: one nearby-search result, a lot or a garage by its classification (or category
    id), or None for anything else."""
    if not isinstance(result, dict):
        return None
    poi = result.get("poi") or {}
    try:
        position = result["position"]
        place = Place(float(position["lat"]), float(position["lon"]))
    except (KeyError, TypeError, ValueError):
        return None
    codes = {
        str(c.get("code", "")) for c in poi.get("classifications") or [] if isinstance(c, dict)
    } | {
        PARKING_CATEGORIES.get(str(c.get("id", "")), "")
        for c in poi.get("categorySet") or []
        if isinstance(c, dict)
    }
    if not codes & {"PARKING_GARAGE", "OPEN_PARKING_AREA"}:
        return None
    return Lot(str(poi.get("name") or "").strip(), place, "PARKING_GARAGE" in codes)


def _osm_lot(element: object) -> Lot | None:
    """PW3: one OpenStreetMap `amenity=parking`: a node's own point, or a way's centre. A
    multi-storey or underground one is a garage. Private ones aren't for visitors."""
    if not isinstance(element, dict):
        return None
    tags = element.get("tags") or {}
    if tags.get("access") in ("private", "no"):
        return None
    point = element.get("center") or element
    try:
        place = Place(float(point["lat"]), float(point["lon"]))
    except (KeyError, TypeError, ValueError):
        return None
    garage = tags.get("parking") in ("multi-storey", "underground")
    return Lot(str(tags.get("name") or "").strip(), place, garage)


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
