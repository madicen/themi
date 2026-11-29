"""RS3: stop kinds and choosing a station (the Themi Route Stops Plan)."""

from __future__ import annotations

from datetime import datetime

import pytest

from themi.connectors.travel import Place, Station
from themi_google.route_stops import (
    KeptStop,
    RouteStopSettings,
    StopPrefs,
    choose_stations,
    kind_for,
    stop_prefs,
)

NONE = StopPrefs((), (), 10)
AT = datetime.fromisoformat("2026-10-21T14:15")  # the stations' local time, as TomTom gives it


def station(name: str, minutes: float, brand: str = "", hours: bool | None = None) -> Station:
    open_hours = None
    local = datetime.fromisoformat
    if hours is True:
        open_hours = ((local("2026-10-21T06:00"), local("2026-10-21T22:00")),)
    elif hours is False:
        open_hours = ((local("2026-10-21T06:00"), local("2026-10-21T12:00")),)
    return Station(name, brand, "1 Main St", Place(37.7, -122.4), int(minutes * 60), open_hours)


@pytest.mark.parametrize(
    ("words", "kind"),
    [("we need to get gas on the way", "gas"), ("fill up first", "gas"),
     ("a gas station", "gas"), ("grab coffee", None), ("", None)],
)  # fmt: skip
def test_the_kind_from_their_words(words: str, kind: str | None) -> None:
    found = kind_for(words)
    assert (found.name if found else None) == kind


def test_fewest_minutes_first() -> None:
    found = [station("Chevron", 6), station("Shell", 2), station("Arco", 4)]
    assert [s.name for s in choose_stations(found, NONE, AT)] == ["Shell"]
    assert [s.name for s in choose_stations(found, NONE, AT, options=True)] == [
        "Shell", "Arco", "Chevron"
    ]  # fmt: skip


def test_closed_ones_are_dropped_and_unknown_hours_kept() -> None:
    found = [
        station("Shell", 2, hours=False),
        station("Arco", 4),
        station("Chevron", 5, hours=True),
    ]
    assert [s.name for s in choose_stations(found, NONE, AT, options=True)] == ["Arco", "Chevron"]


def test_avoided_brands_are_dropped() -> None:
    found = [station("Arco", 2, brand="ARCO"), station("Shell", 4, brand="Shell")]
    prefs = StopPrefs((), ("Arco",), 10)
    assert [s.name for s in choose_stations(found, prefs, AT)] == ["Shell"]


def test_a_preferred_brand_wins_within_three_minutes() -> None:
    found = [station("Shell", 2), station("Costco Gas", 5, brand="Costco")]
    prefs = StopPrefs(("Costco",), (), 10)
    assert [s.name for s in choose_stations(found, prefs, AT)] == ["Costco Gas"]
    further = [station("Shell", 2), station("Costco Gas", 5.5, brand="Costco")]
    assert [s.name for s in choose_stations(further, prefs, AT)] == ["Shell"]


def test_nothing_within_eight_minutes_is_none() -> None:
    assert choose_stations([station("Far", 9)], NONE, AT) == []
    assert choose_stations([], NONE, AT) == []


def test_whose_settings() -> None:
    family = RouteStopSettings(gas_brands_preferred=("Costco, Shell",), minutes_at_the_pump=12)
    assert family.gas_brands_preferred == ("Costco", "Shell")
    assert stop_prefs(family, None) == StopPrefs(("Costco", "Shell"), (), 12)
    assert stop_prefs(family, (("Arco",), (), 0)) == StopPrefs(("Arco",), (), 12)
    assert stop_prefs(family, ((), ("Chevron",), 8)) == StopPrefs(
        ("Costco", "Shell"), ("Chevron",), 8
    )


def test_the_short_name() -> None:
    stop = KeptStop("gas", "Shell", "400 Oak St, Springfield", Place(0, 0), 10)
    assert stop.short == "Shell, Oak St" and stop.noun == "gas"
