"""A fake map service for K4: TomTom's geocoder and router, and OpenStreetMap's Nominatim.

    fake_travel.place("12 Main St", 37.70, -122.40)   # an address it can find
    fake_travel.minutes = 35                           # TomTom's drive time, with traffic
    fake_travel.leg("12 Main St", "Smile Dental", 9)   # one drive's own time (F41d)
    fake_travel.use_tomtom = False                     # no key: Nominatim and an estimate
    fake_travel.fail("route", 500)                     # the next route lookup fails
    fake_travel.station("Shell", "400 Oak St", 37.705, -122.405, extra=2)  # RS2: along the way
    fake_travel.lot("Oak St Garage", 37.781, -122.420, garage=True)  # PW3: TomTom's nearby
    fake_travel.lot("Lot B", 37.781, -122.420, osm=True)              # PW3: OpenStreetMap's

The scenario harness hands Themi a TravelClient over this transport when a test uses the
`fake_travel` fixture. No real network calls.
"""

from __future__ import annotations

import json
from collections import Counter
from itertools import pairwise
from typing import Any
from urllib.parse import unquote

import httpx
import pytest

from tests.fakes.snapshot import Snapshots
from themi.connectors.travel import TravelClient
from themi.storage.secrets import Secret

KEY = "tomtom-test-key"


class FakeTravel(Snapshots):
    SNAPSHOT = ("places", "minutes", "use_tomtom")  # D5a: what `make dev` keeps between runs

    def __init__(self) -> None:
        self.places: dict[str, tuple[float, float]] = {}
        self.minutes = 30
        self.legs: dict[tuple[tuple[float, float], tuple[float, float]], int] = {}
        self.use_tomtom = True
        self.calls: list[tuple[str, dict[str, str]]] = []  # (kind, query params)
        self.stations: list[dict[str, Any]] = []  # RS2: what the along-route search finds
        self.searched: list[dict[str, Any]] = []  # RS2: each search's body (the points)
        self.spots: list[dict[str, Any]] = []  # F101d: shops and offices near home
        self.lots: list[dict[str, Any]] = []  # PW3: TomTom's nearby search's parking
        self.osm_lots: list[dict[str, Any]] = []  # PW3: OpenStreetMap's amenity=parking
        self._failures: Counter[str] = Counter()
        self.transport = httpx.MockTransport(self._handle)

    def place(self, address: str, lat: float, lon: float) -> None:
        self.places[address.lower()] = (lat, lon)

    def leg(self, start: str, end: str, minutes: int) -> None:
        """The drive from one known place to another takes `minutes` (else `minutes`)."""
        self.legs[(self.places[start.lower()], self.places[end.lower()])] = minutes

    def station(
        self, name: str, street: str, lat: float, lon: float, *, extra: int, brand: str = "",
        hours: list[tuple[str, str]] | None = None,
    ) -> str:  # fmt: skip
        """A gas station the along-route search finds, `extra` minutes out of the way, at
        `street` (also found on the map as "<name>, <street>", which it returns). `hours`:
        ISO local (start, end) pairs it's open, or None for unknown."""
        address = f"{name}, {street}"
        self.place(address, lat, lon)
        found: dict[str, Any] = {
            "poi": {"name": name, "brands": [{"name": brand}] if brand else []},
            "address": {"freeformAddress": street},
            "position": {"lat": lat, "lon": lon},
            "detourTime": extra * 60,
        }
        if hours is not None:
            found["poi"]["openingHours"] = {
                "mode": "nextSevenDays",
                "timeRanges": [{"startTime": _part(a), "endTime": _part(b)} for a, b in hours],
            }
        self.stations.append(found)
        return address

    def spot(self, name: str, address: str, lat: float, lon: float, *, brand: str = "") -> str:
        """F101d: a shop or an office the search near home finds by its name, at `address`
        (also found on the map as "<name>, <address>", which it returns)."""
        self.place(f"{name}, {address}", lat, lon)
        self.spots.append(
            {"name": name, "address": address, "lat": lat, "lon": lon, "brand": brand}
        )
        return f"{name}, {address}"

    def lot(
        self, name: str, lat: float, lon: float, *, garage: bool = False, osm: bool = False,
        private: bool = False,
    ) -> None:  # fmt: skip
        """PW3: somewhere to park that the nearby search (or, `osm`, Overpass) finds, wherever
        the search is centred (a test places lots near the place it asks about)."""
        if osm:
            tags = {"amenity": "parking", "name": name}
            if garage:
                tags["parking"] = "multi-storey"
            if private:
                tags["access"] = "private"
            self.osm_lots.append({"type": "way", "center": {"lat": lat, "lon": lon}, "tags": tags})
            return
        code = "PARKING_GARAGE" if garage else "OPEN_PARKING_AREA"
        self.lots.append({
            "type": "POI", "position": {"lat": lat, "lon": lon},
            "poi": {"name": name, "classifications": [{"code": code, "names": []}]},
        })  # fmt: skip

    def fail(self, kind: str, status: int = 500, times: int = 1) -> None:
        self._failures[f"{kind}:{status}"] += times

    def client(self) -> TravelClient:
        return TravelClient(
            Secret(KEY) if self.use_tomtom else None,
            tomtom_url="https://tomtom.test",
            nominatim_url="https://osm.test",
            overpass_url="https://overpass.test/api/interpreter",
            transport=self.transport,
        )

    def count(self, kind: str) -> int:
        return sum(1 for k, _ in self.calls if k == kind)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        path = request.url.path
        if request.url.host == "tomtom.test" and path.startswith("/search/2/geocode/"):
            kind, query = (
                "geocode",
                unquote(path.removeprefix("/search/2/geocode/").removesuffix(".json")),
            )
        elif request.url.host == "tomtom.test" and path.startswith("/routing/1/calculateRoute/"):
            kind, query = "route", ""
        elif request.url.host == "tomtom.test" and path.startswith("/search/2/searchAlongRoute/"):
            assert request.method == "POST"
            kind, query = "along_route", ""
        elif request.url.host == "tomtom.test" and path == "/search/2/nearbySearch/.json":
            kind, query = "nearby", ""
        elif request.url.host == "tomtom.test" and path.startswith("/search/2/search/"):
            kind = "near"
            query = unquote(path.removeprefix("/search/2/search/").removesuffix(".json"))
        elif request.url.host == "overpass.test":
            kind, query = "overpass", params.get("data", "")
            assert "Themi" in request.headers.get("User-Agent", "")
        elif request.url.host == "osm.test" and path == "/search":
            kind, query = "nominatim", params.get("q", "")
            if params.get("bounded") == "1":
                kind = "osm_near"
            assert "Themi" in request.headers.get("User-Agent", "")  # Nominatim's policy
        else:
            return httpx.Response(404)
        self.calls.append((kind, params))
        for failure in list(self._failures):
            name, status = failure.split(":")
            if name == kind and self._failures[failure]:
                self._failures[failure] -= 1
                return httpx.Response(int(status))
        if kind == "route":
            assert params.get("key") == KEY and params.get("traffic") == "true"
            ends = path.removeprefix("/routing/1/calculateRoute/").split("/")[0].split(":")
            stops = [tuple(float(x) for x in end.split(",")) for end in ends]
            legs = []
            for a, b in pairwise(stops):
                minutes = self.legs.get((a, b), self.minutes)  # type: ignore[arg-type]
                middle = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                legs.append(
                    {
                        "summary": {"travelTimeInSeconds": minutes * 60},
                        "points": [{"latitude": p[0], "longitude": p[1]} for p in (a, middle, b)],
                    }
                )
            total = sum(leg["summary"]["travelTimeInSeconds"] for leg in legs)
            route: dict[str, Any] = {"summary": {"travelTimeInSeconds": total}}
            if params.get("routeRepresentation") != "summaryOnly":
                route["legs"] = legs
            return _json({"routes": [route]})
        if kind == "along_route":
            assert params.get("key") == KEY
            body = json.loads(request.content)
            self.searched.append(body)
            assert len(body["route"]["points"]) >= 2
            most = int(params["maxDetourTime"])
            found = [s for s in self.stations if s["detourTime"] <= most]
            return _json({"results": found[: int(params.get("limit", "10"))]})
        if kind == "nearby":
            assert params.get("key") == KEY and params.get("categorySet") == "7313,7369"
            return _json({"results": self.lots[: int(params.get("limit", "10"))]})
        if kind in ("near", "osm_near"):  # the search is loose: any word of the name will do
            words = set(query.lower().split())
            spots = [
                s for s in self.spots if words & set(f"{s['name']} {s['brand']}".lower().split())
            ]
            if kind == "osm_near":
                assert len(params["viewbox"].split(",")) == 4
                return _json([
                    {"lat": str(s["lat"]), "lon": str(s["lon"]), "name": s["name"],
                     "display_name": f"{s['name']}, {s['address']}",
                     "extratags": {"brand": s["brand"]} if s["brand"] else None}
                    for s in spots
                ])  # fmt: skip
            assert params.get("key") == KEY and params["radius"] == "100000"
            return _json({"results": [
                {"position": {"lat": s["lat"], "lon": s["lon"]},
                 "address": {"freeformAddress": s["address"]},
                 "poi": {"name": s["name"],
                         "brands": [{"name": s["brand"]}] if s["brand"] else []}}
                for s in spots
            ]})  # fmt: skip
        if kind == "overpass":
            assert "[amenity=parking]" in query and "around:800," in query
            return _json({"elements": self.osm_lots})
        found = self.places.get(query.lower())
        if kind == "geocode":
            assert params.get("key") == KEY
            results = [{"position": {"lat": found[0], "lon": found[1]}}] if found else []
            return _json({"results": results})
        return _json([{"lat": str(found[0]), "lon": str(found[1])}] if found else [])


def _part(iso: str) -> dict[str, Any]:
    date, clock = iso.split("T")
    hour, minute = clock.split(":")[:2]
    return {"date": date, "hour": int(hour), "minute": int(minute)}


def _json(body: Any) -> httpx.Response:
    return httpx.Response(
        200, content=json.dumps(body), headers={"Content-Type": "application/json"}
    )


@pytest.fixture
def fake_travel() -> FakeTravel:
    return FakeTravel()
