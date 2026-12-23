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
