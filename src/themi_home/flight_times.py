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
    departures: str = ""  # FL6: the departures curb, where it's another address

    @property
    def departures_curb(self) -> str:
        return self.departures or self.curb


# A few airports' arrivals and cell phone lots, as data (kept short: one family's airports;
# any other airport is its code and its name from the reading, with no lot named).
AIRPORTS = {
    a.code: a
    for a in (
        Airport("SFO", "US", "SFO", "SFO Arrivals, San Francisco International Airport, CA",
                "the cell phone lot", 4,
                "SFO Departures, San Francisco International Airport, CA"),
        Airport("OAK", "US", "OAK", "Oakland International Airport, Oakland, CA",
                "the cell phone lot", 3),
        Airport("SJC", "US", "SJC", "San Jose International Airport, San Jose, CA",
                "the cell phone lot", 4),
        Airport("LAX", "US", "LAX", "LAX Arrivals, Los Angeles International Airport, CA",
                "the cell phone waiting lot", 8,
                "LAX Departures, Los Angeles International Airport, CA"),
        Airport("SEA", "US", "SEA", "SEA Arrivals, Seattle-Tacoma International Airport, WA",
                "the cell phone lot", 4,
                "SEA Departures, Seattle-Tacoma International Airport, WA"),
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


# ----- FL6: back from the scheduled departure ---------------------------------------------

BOARDING = 30  # at the gate this long before departure: boarding starts
WALK_TO_GATE = 10
SECURITY = 25
SECURITY_PRECHECK = 10
BAG_DROP = 10
CUTOFF = 45  # bag drop closes this long before a domestic departure (the scheduled one)
CUTOFF_ABROAD = 60
# Each airline's bag drop cutoff, domestic and abroad, in minutes before the scheduled
# departure, from its own pages (checked 23 Dec 2026). Where a page gives a range, the
# earliest close: a bag dropped early costs minutes, one dropped late misses the flight.
# Delta and American are the defaults (45 and 60).
CUTOFFS = {
    "UA": (45, 60),  # united.com, Airport process
    "WN": (45, 60),  # southwest.com, Checked bag policy
    "AS": (50, 60),  # alaskaair.com airport pages: 50 at most, 60 for international
    "B6": (60, 60),  # jetblue.com: 45 to 60 domestic, 60 to 80 abroad; its contract says 60
    "HA": (45, 60),  # hawaiianairlines.com: 45 Hawaii to the mainland, 60 international
}
# Airports that close bag drop earlier than any airline's own cutoff, domestic and abroad
# (the later of the two wins): United's 90 for Honolulu's international flights, Delta's
# 60 at JFK, 90 at St. Thomas for every airline.
AIRPORT_CUTOFFS = {"HNL": (45, 90), "JFK": (60, 60), "STT": (90, 90)}
CHECK_IN_OPENS = timedelta(hours=24)


@dataclass(frozen=True)
class Departure:
    """A departure's times, back from the scheduled one."""

    boarding: datetime  # at the gate
    security: datetime  # into the security line
    bag_drop_by: datetime | None  # bags dropped by (with a bag)
    curb: datetime  # at the airport's departures curb
    steps: tuple[Step, ...]
    shift: int  # minutes a posted delay moved it


def going_abroad(reading: Reading) -> bool:
    return bool(
        reading.dep_country and reading.arr_country and reading.dep_country != reading.arr_country
    )


def bag_cutoff(reading: Reading, airline: str) -> int:
    """Minutes before the scheduled departure bag drop closes: the airline's, or the
    departure airport's when that's earlier."""
    abroad = going_abroad(reading)
    pick = 1 if abroad else 0
    ours = CUTOFFS.get(airline, (CUTOFF, CUTOFF_ABROAD))[pick]
    there = AIRPORT_CUTOFFS.get(reading.dep_iata)
    return max(ours, there[pick]) if there else ours


def delay_shift(reading: Reading) -> int:
    """The plan's delay rule, its first half: half a posted delay at most, rounded down to
    5 minutes. A delay only hinted at isn't posted, so moves nothing."""
    scheduled, estimated = reading.scheduled_dep, reading.estimated_dep
    if scheduled is None or estimated is None or estimated <= scheduled:
        return 0
    late = int((estimated - scheduled).total_seconds() // 60)
    return (late // 2) // 5 * 5


def departure(
    reading: Reading,
    *,
    airline: str,
    bag: bool,
    precheck: bool = False,
    learned: dict[str, int] | None = None,
) -> Departure | None:
    """At the gate as boarding starts, the walk to it, security, and bag drop done before
    the airline's cutoff, all from the scheduled departure; then a posted delay's shift,
    never past what makes bag drop on the scheduled time."""
    scheduled = reading.scheduled_dep
    if scheduled is None:
        return None
    learned = learned or {}
    steps = [
        Step("boarding", learned.get("boarding", BOARDING), "boarding"),
        Step("walk_gate", learned.get("walk_gate", WALK_TO_GATE), "the walk to the gate"),
        Step(
            "security",
            learned.get("security", SECURITY_PRECHECK if precheck else SECURITY),
            "security",
        ),
    ]
    boarding = scheduled - timedelta(minutes=steps[0].minutes)
    security = boarding - timedelta(minutes=steps[1].minutes + steps[2].minutes)
    bag_by: datetime | None = None
    curb = security
    if bag:
        drop = Step("bag_drop", learned.get("bag_drop", BAG_DROP), "bag drop")
        steps.append(drop)
        bag_by = min(security, scheduled - timedelta(minutes=bag_cutoff(reading, airline)))
        curb = bag_by - timedelta(minutes=drop.minutes)
    shift = delay_shift(reading)
    if shift:
        moved = curb + timedelta(minutes=shift)
        if bag:  # bag drop closes on the scheduled time, whatever the delay
            latest = scheduled - timedelta(minutes=bag_cutoff(reading, airline) + BAG_DROP)
            moved = max(curb, min(moved, latest))
        shift = int((moved - curb).total_seconds() // 60)
        curb, security, boarding = (
            t + timedelta(minutes=shift) for t in (curb, security, boarding)
        )
        if bag_by is not None:
            bag_by = curb + timedelta(minutes=steps[-1].minutes)
    return Departure(boarding, security, bag_by, curb, tuple(steps), shift)
