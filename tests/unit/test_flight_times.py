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


# ----- FL6: back from the scheduled departure ---------------------------------------------

LEAVES = datetime(2026, 10, 22, 15, 25, tzinfo=UTC)  # 7:25 am at SFO


def outbound(late: int = 0, arr_country: str = "US") -> Reading:
    return Reading(
        "HA11", "", "scheduled", "SFO", "HNL", dep_country="US", arr_country=arr_country,
        scheduled_dep=LEAVES,
        estimated_dep=LEAVES + timedelta(minutes=late) if late else None,
    )  # fmt: skip


def before(moment: datetime | None) -> int:
    assert moment is not None
    return int((LEAVES - moment).total_seconds() // 60)


def test_each_departure_step() -> None:
    from themi_home.flight_times import departure

    carry = departure(outbound(), airline="UA", bag=False)
    assert carry is not None
    assert (before(carry.boarding), before(carry.security), before(carry.curb)) == (30, 65, 65)
    assert carry.bag_drop_by is None
    quick = departure(outbound(), airline="UA", bag=False, precheck=True)
    assert quick is not None and before(quick.curb) == 50
    # a bag: dropped before security (it closes 45 minutes before, later than that)
    bag = departure(outbound(), airline="UA", bag=True)
    assert bag is not None and (before(bag.bag_drop_by), before(bag.curb)) == (65, 75)
    # with PreCheck the airline's cutoff is what binds: JetBlue closes bag drop at 60 minutes
    b6 = departure(outbound(), airline="B6", bag=True, precheck=True)
    assert b6 is not None and (before(b6.bag_drop_by), before(b6.curb)) == (60, 70)
    # Hawaiian's 45 doesn't: bags are dropped before security, 50 minutes before
    ha = departure(outbound(), airline="HA", bag=True, precheck=True)
    assert ha is not None and (before(ha.bag_drop_by), before(ha.curb)) == (50, 60)
    abroad = departure(outbound(arr_country="JP"), airline="UA", bag=True, precheck=True)
    assert abroad is not None and before(abroad.bag_drop_by) == 60
    learned = departure(outbound(), airline="UA", bag=False, learned={"security": 40})
    assert learned is not None and before(learned.curb) == 80


def test_the_delay_rule() -> None:
    from themi_home.flight_times import delay_shift, departure

    assert delay_shift(outbound(late=40)) == 20
    assert delay_shift(outbound(late=33)) == 15  # half, rounded down to 5 minutes
    assert delay_shift(outbound(late=-10)) == 0
    # carry-on only: half the delay
    carry = departure(outbound(late=40), airline="UA", bag=False)
    assert carry is not None and (before(carry.curb), carry.shift) == (45, 20)
    # a bag: never past bag drop on the scheduled time (45 + 10 before)
    bag = departure(outbound(late=60), airline="UA", bag=True)
    assert bag is not None and (before(bag.curb), bag.shift) == (55, 20)
    assert before(bag.bag_drop_by) == 45
    # when the cutoff already binds, a delay moves nothing
    b6 = departure(outbound(late=60), airline="B6", bag=True, precheck=True)
    assert b6 is not None and (before(b6.curb), b6.shift) == (70, 0)


def test_each_airlines_bag_cutoff() -> None:
    """The airlines' own cutoffs (checked 23 Dec 2026), and the airports that close earlier."""
    from themi_home.flight_times import bag_cutoff

    def flying(dep: str, arr_country: str = "US") -> Reading:
        return Reading("X1", "", "scheduled", dep, "HNL", dep_country="US",
                       arr_country=arr_country, scheduled_dep=LEAVES)  # fmt: skip

    home, abroad = flying("SFO"), flying("SFO", "JP")
    said = {
        a: (bag_cutoff(home, a), bag_cutoff(abroad, a))
        for a in ("UA", "WN", "AS", "B6", "HA", "DL", "AA")
    }
    assert said == {
        "UA": (45, 60), "WN": (45, 60), "AS": (50, 60), "B6": (60, 60), "HA": (45, 60),
        "DL": (45, 60), "AA": (45, 60),
    }  # fmt: skip
    assert bag_cutoff(flying("HNL", "JP"), "UA") == 90  # Honolulu, international
    assert bag_cutoff(flying("HNL"), "HA") == 45
    assert bag_cutoff(flying("JFK"), "DL") == 60
    assert bag_cutoff(flying("STT"), "B6") == 90
