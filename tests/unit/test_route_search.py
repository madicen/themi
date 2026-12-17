"""RS2: a route through a waypoint, its points, and TomTom's along-route search (the fake)."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from tests.fakes.travel import FakeTravel
from themi.connectors.travel import MAX_POINTS, Place, TravelError, distance_km, thin

ARRIVE = datetime(2026, 10, 21, 15, tzinfo=ZoneInfo("America/Los_Angeles"))
HOME, DENTIST, SHELL = Place(37.7, -122.4), Place(37.78, -122.42), Place(37.705, -122.405)
FUEL = {"fuelSet": "Petrol"}


@pytest.fixture
def fake() -> FakeTravel:
    fake = FakeTravel()
    fake.place("home", HOME.lat, HOME.lon)
    fake.place("dentist", DENTIST.lat, DENTIST.lon)
    return fake


async def test_a_plain_route_asks_for_no_points(fake: FakeTravel) -> None:
    route = await fake.client().route(HOME, DENTIST, ARRIVE)
    assert route.points == ()
    assert fake.calls[-1][1]["routeRepresentation"] == "summaryOnly"


async def test_the_points_come_when_kept(fake: FakeTravel) -> None:
    route = await fake.client().route(HOME, DENTIST, ARRIVE, keep_points=True)
    assert route.points[0] == HOME and route.points[-1] == DENTIST
    assert "routeRepresentation" not in fake.calls[-1][1]


async def test_through_a_waypoint_its_both_legs(fake: FakeTravel) -> None:
    shell = fake.station("Shell", "400 Oak St", SHELL.lat, SHELL.lon, extra=2)
    fake.leg("home", shell, 4)
    fake.leg(shell, "dentist", 33)
    route = await fake.client().route(HOME, DENTIST, ARRIVE, via=SHELL)
    assert route.minutes == 37 and route.traffic


async def test_without_a_key_the_waypoint_is_two_estimates(fake: FakeTravel) -> None:
    fake.use_tomtom = False
    route = await fake.client().route(HOME, DENTIST, ARRIVE, via=SHELL)
    assert not route.traffic and route.minutes >= 10
    assert fake.count("route") == 0


async def test_the_search_finds_stations_fewest_minutes_first(fake: FakeTravel) -> None:
    fake.station("Chevron", "9 Elm St", 37.72, -122.41, extra=6, brand="Chevron")
    fake.station("Shell", "400 Oak St", SHELL.lat, SHELL.lon, extra=2, brand="Shell",
                 hours=[("2026-10-21T06:00", "2026-10-21T22:00")])  # fmt: skip
    client = fake.client()
    route = await client.route(HOME, DENTIST, ARRIVE, keep_points=True)
    found = await client.along_route(route.points, filters=FUEL, max_detour_seconds=480)
    assert [(s.name, s.brand, s.address, s.extra_seconds) for s in found] == [
        ("Shell", "Shell", "400 Oak St", 120),
        ("Chevron", "Chevron", "9 Elm St", 360),
    ]
    assert found[0].open_at(datetime.fromisoformat("2026-10-21T14:15")) is True
    assert found[0].open_at(datetime.fromisoformat("2026-10-21T23:00")) is False
    assert found[1].open_at(datetime.fromisoformat("2026-10-21T14:15")) is None  # hours unknown
    params = fake.calls[-1][1]
    assert params["fuelSet"] == "Petrol" and params["maxDetourTime"] == "480"
    assert params["openingHours"] == "nextSevenDays"


async def test_the_search_keeps_to_the_detour_and_may_find_none(fake: FakeTravel) -> None:
    fake.station("Far", "1 Away Rd", 37.9, -122.6, extra=20)
    found = await fake.client().along_route((HOME, DENTIST), filters=FUEL, max_detour_seconds=480)
    assert found == []


async def test_a_failed_search_and_no_key_are_errors(fake: FakeTravel) -> None:
    fake.fail("along_route", 500)
    with pytest.raises(TravelError):
        await fake.client().along_route((HOME, DENTIST), filters=FUEL, max_detour_seconds=480)
    fake.use_tomtom = False
    with pytest.raises(TravelError, match="TomTom key"):
        await fake.client().along_route((HOME, DENTIST), filters=FUEL, max_detour_seconds=480)


async def test_a_long_route_is_thinned_and_keeps_its_ends(fake: FakeTravel) -> None:
    points = tuple(Place(37 + i / 10000, -122.0) for i in range(2000))
    thinned = thin(points)
    assert len(thinned) == MAX_POINTS and thinned[0] == points[0] and thinned[-1] == points[-1]
    await fake.client().along_route(points, filters=FUEL, max_detour_seconds=480)
    assert len(fake.searched[-1]["route"]["points"]) == MAX_POINTS


async def test_the_search_is_tallied(fake: FakeTravel) -> None:
    counted: list[int] = []
    client = fake.client()
    client.tally = counted.append  # type: ignore[assignment]
    await client.along_route((HOME, DENTIST), filters=FUEL, max_detour_seconds=480)
    assert counted == [200]


# ----- F101d (bug #350): a shop's name is the nearest one to home ------------------------


def safeways(fake: FakeTravel) -> None:
    fake.spot("Safeway", "1 Far Ave, Oldtown", 37.80, -122.50)
    fake.spot("Safeway Pharmacy", "2 Near Rd, Springfield", 37.701, -122.401)
    fake.spot("Safeway", "570 Shore Blvd, Springfield", 37.71, -122.41)
    fake.spot("Safeway", "9 Prairie Rd, Illinois", 37.7, -89.2)  # the Pi's, 2,905 km away


@pytest.mark.parametrize("key", [True, False])
async def test_the_nearest_of_that_name_comes_first(fake: FakeTravel, key: bool) -> None:
    safeways(fake)
    fake.use_tomtom = key
    found = await fake.client().near("Safeway", HOME, 100)
    assert [s.street for s in found] == ["570 Shore Blvd", "1 Far Ave"]
    assert distance_km(HOME, found[0].place) < distance_km(HOME, found[1].place)
    assert fake.calls[-1][0] == ("near" if key else "osm_near")


async def test_a_brand_and_a_longer_name_are_found(fake: FakeTravel) -> None:
    fake.spot("Costco Wholesale", "3 Elm St, Springfield", 37.72, -122.42, brand="Costco")
    fake.spot("Contemporary Dental Care", "4 Elm St, Springfield", 37.72, -122.43)
    client = fake.client()
    assert [s.name for s in await client.near("Costco", HOME, 100)] == ["Costco Wholesale"]
    (dental,) = await client.near("Contemporary Dental", HOME, 100)
    assert dental.address == "4 Elm St, Springfield"
    assert await client.near("Elm", HOME, 100) == []


async def test_a_failed_search_near_home_says_so(fake: FakeTravel) -> None:
    fake.fail("near", 500)
    with pytest.raises(TravelError):
        await fake.client().near("Safeway", HOME, 100)
