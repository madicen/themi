"""FL1, FL3, FL6: a flight's times, worked out in code from its reading (the Themi Flights
Plan, "Timing a pickup" and "Timing a departure and a drop-off").

Every minute here is a default; FL8 learns each one (`Learned`), and a said time wins.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from themi.connectors.flights import Reading

TAXI_IN = 8  # minutes from touchdown to the gate, until learned per airport


@dataclass(frozen=True)
class Airport:
    code: str
    country: str  # ISO 3166 alpha-2
    words: str  # how it's said ("SFO")
    curb: str  # where Themi meets them: the address the drive goes to
    cell_lot: str = ""  # where to wait, when it has one
    cell_lot_minutes: int = 0  # from the lot to arrivals


# A few airports' arrivals and cell phone lots, as data (kept short: one family's airports;
# any other airport is its code and its name from the reading, with no lot named).
AIRPORTS = {
    a.code: a
    for a in (
        Airport("SFO", "US", "SFO", "SFO Arrivals, San Francisco International Airport, CA",
                "the cell phone lot", 4),
        Airport("OAK", "US", "OAK", "Oakland International Airport, Oakland, CA",
                "the cell phone lot", 3),
        Airport("SJC", "US", "SJC", "San Jose International Airport, San Jose, CA",
                "the cell phone lot", 4),
        Airport("LAX", "US", "LAX", "LAX Arrivals, Los Angeles International Airport, CA",
                "the cell phone waiting lot", 8),
        Airport("SEA", "US", "SEA", "SEA Arrivals, Seattle-Tacoma International Airport, WA",
                "the cell phone lot", 4),
        Airport("HNL", "US", "HNL", "Daniel K. Inouye International Airport, Honolulu, HI",
                "the cell phone lot", 5),
    )
}  # fmt: skip


def airport(code: str, reading: Reading | None = None, *, arriving: bool = True) -> Airport:
    """The airport by its code: the table's, else one made from the reading."""
    if code in AIRPORTS:
        return AIRPORTS[code]
    name = ""
    country = ""
    if reading is not None:
        name = reading.arr_name if arriving else reading.dep_name
        country = reading.arr_country if arriving else reading.dep_country
    return Airport(code, country, code, f"{name or code} airport")


def gate_time(reading: Reading, taxi_in: int = TAXI_IN) -> datetime | None:
    """When the plane reaches the gate: the arrival (actual, else estimated, else
    scheduled) plus the taxi in. AirLabs' arrival is the runway's."""
    arrival = reading.arrival
    return arrival + timedelta(minutes=taxi_in) if arrival else None


# ----- FL3: from the gate to the curb ------------------------------------------------------

OFF_PLANE = 10
WIDE_BODY_OFF = 20
ASSISTANCE_OFF = 30
CUSTOMS = 45
GLOBAL_ENTRY = 15
BAGS = 25
BAGS_AFTER_CUSTOMS = 10  # the bags come out during immigration
WALK_OUT = 10
EARLY = 5  # be at the curb this long before they're out
# ICAO types with two aisles: more people ahead of them off the plane
WIDE_BODIES = frozenset(
    "A306 A30B A310 A332 A333 A337 A338 A339 A342 A343 A345 A346 A359 A35K A388 B744 B748 "
    "B74S B752 B762 B763 B764 B772 B773 B77L B77W B778 B779 B788 B789 B78X IL96 MD11".split()
)


@dataclass(frozen=True)
class Step:
    key: str  # "off", "customs", "bags", "walk": what FL8 learns it by
    minutes: int
    words: str  # "off the plane", "customs", "the bags", "the walk out"


def abroad(reading: Reading, here: Airport) -> bool:
    """From another country (customs), from the departure's country alone: never asked."""
    country = here.country or reading.arr_country
    return bool(reading.dep_country and country and reading.dep_country != country)


def pickup_steps(
    reading: Reading,
    here: Airport,
    *,
    bag: bool,
    assistance: bool = False,
    global_entry: bool = False,
    learned: dict[str, int] | None = None,
) -> list[Step]:
    """The steps from the gate to the curb, each its default unless learned (FL8)."""
    learned = learned or {}
    wide = reading.aircraft in WIDE_BODIES
    off = ASSISTANCE_OFF if assistance else WIDE_BODY_OFF if wide else OFF_PLANE
    found = [Step("off", off, "off the plane")]
    customs = abroad(reading, here)
    if customs:
        found.append(Step("customs", GLOBAL_ENTRY if global_entry else CUSTOMS, "customs"))
    if bag:
        found.append(Step("bags", BAGS_AFTER_CUSTOMS if customs else BAGS, "the bags"))
    found.append(Step("walk", WALK_OUT, "the walk out"))
    return [Step(s.key, learned.get(s.key, s.minutes), s.words) for s in found]


def out_time(gate: datetime, steps: list[Step]) -> datetime:
    return gate + timedelta(minutes=sum(s.minutes for s in steps))
