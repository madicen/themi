"""RS2: TomTom's routing and along-route search, for real. Opt-in: `make test-live`.

Needs THEMI_LIVE_TOMTOM_KEY (a TomTom key; three requests a run).
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import pytest

from themi.connectors.travel import Place, TravelClient
from themi.storage.secrets import Secret

KEY = os.environ.get("THEMI_LIVE_TOMTOM_KEY")

pytestmark = pytest.mark.skipif(not KEY, reason="set THEMI_LIVE_TOMTOM_KEY")


async def test_gas_along_a_real_drive() -> None:
    assert KEY
    client = TravelClient(Secret(KEY))
    start, end = Place(37.7749, -122.4194), Place(37.4419, -122.1430)  # SF to Palo Alto
    arrive = datetime.now(UTC) + timedelta(hours=3)
    route = await client.route(start, end, arrive, keep_points=True)
    assert route.minutes > 15 and len(route.points) > 10
    found = await client.along_route(
        route.points, filters={"fuelSet": "Petrol"}, max_detour_seconds=480
    )
    assert found, "no gas station within 8 minutes of a 50 km drive"
    assert all(s.extra_seconds <= 480 for s in found)
    through = await client.route(start, end, arrive, via=found[0].place)
    assert through.minutes >= route.minutes - 1


async def test_pw3_the_parking_category_ids_and_a_real_search() -> None:
    """PW3: the ids in PARKING_CATEGORIES are TomTom's parking garage and open parking area
    (from a third-party list; TomTom's pages name them only), and a search near a downtown
    hospital finds parking. Two requests."""
    import httpx

    from themi.connectors.travel import PARKING_CATEGORIES

    assert KEY
    async with httpx.AsyncClient(timeout=20) as http:
        response = await http.get(
            "https://api.tomtom.com/search/2/poiCategories.json", params={"key": KEY}
        )
    names = {str(c["id"]): str(c["name"]).lower() for c in response.json()["poiCategories"]}
    for found, code in PARKING_CATEGORIES.items():
        assert "parking" in names.get(found, ""), (found, code, names.get(found))
    garage = next(k for k, v in PARKING_CATEGORIES.items() if v == "PARKING_GARAGE")
    assert "garage" in names[garage], names[garage]
    client = TravelClient(Secret(KEY))
    lots = await client.parking_near(Place(37.4337, -122.1757))  # Stanford Hospital
    assert lots, "no parking within 800 m of Stanford Hospital"
