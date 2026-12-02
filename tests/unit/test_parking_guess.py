"""PW3: the map's guess at parking and the walk in, from the lots near a place."""

from __future__ import annotations

from themi.connectors.travel import Lot, Place, _osm_lot, _tomtom_lot, walk_guess

DOOR = Place(37.780, -122.420)
NORTH_100M = Place(37.7809, -122.420)  # about 100 m


def test_nothing_found_is_no_guess() -> None:
    assert walk_guess(DOOR, []) is None


def test_a_lot_and_a_garage() -> None:
    # 100 m in a straight line, 130 by the streets: 2 minutes' walk, plus parking
    assert walk_guess(DOOR, [Lot("Lot B", NORTH_100M, garage=False)]) == (
        4,
        "Lot B (lot), about 130 m walk",
    )
    assert walk_guess(DOOR, [Lot("", NORTH_100M, garage=True)]) == (6, "a garage, about 130 m walk")


def test_the_nearest_counts_and_its_at_most_20() -> None:
    far = Lot("Far", Place(37.789, -122.420), garage=True)  # 1 km: 1.3 km to walk
    near = Lot("Near", NORTH_100M, garage=False)
    assert walk_guess(DOOR, [far, near]) == (4, "Near (lot), about 130 m walk")
    assert walk_guess(DOOR, [far])[0] == 20  # type: ignore[index]


def test_reading_tomtoms_and_openstreetmaps_answers() -> None:
    garage = {
        "position": {"lat": 37.7809, "lon": -122.42},
        "poi": {"name": "Oak St Garage", "classifications": [{"code": "PARKING_GARAGE"}]},
    }
    by_id = {"position": {"lat": 1, "lon": 2}, "poi": {"name": "", "categorySet": [{"id": 7369}]}}
    cafe = {
        "position": {"lat": 1, "lon": 2},
        "poi": {"name": "Cafe", "categorySet": [{"id": 7315}]},
    }
    assert _tomtom_lot(garage) == Lot("Oak St Garage", NORTH_100M, garage=True)
    assert _tomtom_lot(by_id) == Lot("", Place(1, 2), garage=False)
    assert _tomtom_lot(cafe) is None
    way = {"center": {"lat": 1, "lon": 2}, "tags": {"amenity": "parking", "parking": "underground"}}
    assert _osm_lot(way) == Lot("", Place(1, 2), garage=True)
    assert (
        _osm_lot({"lat": 1, "lon": 2, "tags": {"amenity": "parking", "access": "private"}}) is None
    )
