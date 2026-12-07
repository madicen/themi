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


def test_the_nearest_counts() -> None:
    far = Lot("Far", Place(37.789, -122.420), garage=True)  # 1 km: 1.3 km to walk
    near = Lot("Near", NORTH_100M, garage=False)
    assert walk_guess(DOOR, [far, near]) == (4, "Near (lot), about 130 m walk")


def test_f82c_a_lot_far_from_the_door_is_no_lot() -> None:
    """Bug #331: the in-laws' house, the nearest lot about 590 m away, was guessed as 13
    minutes. Over 400 m in a straight line, nobody parks there for it (F82c, which replaced
    PW3's "at most 20" for a 1 km lot: no lot that far counts any more)."""
    assert walk_guess(DOOR, [Lot("Far", Place(37.789, -122.420), garage=True)]) is None
    in_laws = Place(37.411784, -122.133222)
    lot = Lot("Parking", Place(37.4171, -122.1332), garage=False)  # about 590 m north
    assert walk_guess(in_laws, [lot]) is None
    near = Lot("", Place(37.7822, -122.420), garage=False)  # about 245 m: still a lot
    assert walk_guess(DOOR, [near]) == (7, "a lot, about 320 m walk")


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


def test_f82c_far_lot_guesses_kept_before_become_no_lot() -> None:
    """The Pi's 790 La Para guess (13 min, a lot 770 m' walk away) becomes no lot found;
    a near lot's guess and a said row stay."""
    from themi.storage.db import Database
    from themi.storage.migrations import apply, discover

    db = Database(":memory:")
    apply(db, [m for m in discover() if m.version < 208])
    rows = [
        ("37.4118,-122.1332", 13, "estimate", "Parking (lot), about 770 m walk"),
        ("37.4006,-122.1061", 3, "estimate", "555 Showers Dr Parking (lot), about 60 m walk"),
        ("37.4337,-122.1776", 10, "said", "about 900 m walk from the lot"),
    ]
    for key, minutes, source, note in rows:
        db.execute(
            "INSERT INTO place_walkins (spot, name, minutes, source, note, estimated_at, "
            "updated_at) VALUES (?, '', ?, ?, ?, '2026-12-05', '2026-12-05')",
            (key, minutes, source, note),
        )
    apply(db)
    got = {
        r["spot"]: (r["minutes"], r["source"], r["note"])
        for r in db.query("SELECT * FROM place_walkins")
    }
    assert got["37.4118,-122.1332"] == (None, "", "no lot found nearby")
    assert got["37.4006,-122.1061"][0] == 3
    assert got["37.4337,-122.1776"] == (10, "said", "about 900 m walk from the lot")
