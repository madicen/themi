"""FL3: the steps from the gate to the curb, each on and off."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from themi.connectors.flights import Reading
from themi_home.flight_times import AIRPORTS, airport, gate_time, out_time, pickup_steps

LANDS = datetime(2026, 10, 21, 23, 27, tzinfo=UTC)
SFO = AIRPORTS["SFO"]


def reading(dep_country: str = "US", aircraft: str = "B739") -> Reading:
    return Reading(
        "UA1532", "", "scheduled", "ORD", "SFO", dep_country=dep_country, arr_country="US",
        scheduled_arr=LANDS, aircraft=aircraft,
    )  # fmt: skip


def minutes(**options: object) -> dict[str, int]:
    r = reading(str(options.pop("dep_country", "US")), str(options.pop("aircraft", "B739")))
    return {s.key: s.minutes for s in pickup_steps(r, SFO, **options)}  # type: ignore[arg-type]


def test_domestic_with_a_bag_is_out_45_minutes_after_the_gate() -> None:
    r = reading()
    gate = gate_time(r)
    assert gate is not None and gate == LANDS + timedelta(minutes=8)
    assert out_time(gate, pickup_steps(r, SFO, bag=True)) == gate + timedelta(minutes=45)


def test_each_step() -> None:
    assert minutes(bag=True) == {"off": 10, "bags": 25, "walk": 10}
    assert minutes(bag=False) == {"off": 10, "walk": 10}
    assert minutes(bag=False, aircraft="B77W")["off"] == 20  # a wide-body
    assert minutes(bag=False, assistance=True)["off"] == 30
    assert minutes(bag=True, dep_country="HK") == {"off": 10, "customs": 45, "bags": 10,
                                                   "walk": 10}  # fmt: skip
    assert minutes(bag=False, dep_country="HK", global_entry=True)["customs"] == 15
    assert minutes(bag=True, learned={"bags": 15})["bags"] == 15  # FL8


def test_an_airport_not_in_the_table_comes_from_the_reading() -> None:
    r = Reading("BA1", "", "scheduled", "SFO", "LHR", arr_name="Heathrow", arr_country="GB")
    found = airport("LHR", r)
    assert (found.country, found.cell_lot) == ("GB", "")
    assert "Heathrow" in found.curb
