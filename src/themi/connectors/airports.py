"""A few airports, as data (kept short: one family's airports; F111c moved them here from
Flights' `flight_times`, so travel and the calendar know "SFO airport" with Flights off).

`named_airport` reads a place someone said: "SFO", "SFO airport", "Oakland airport" are the
airport, never the nearest business with those words in its name (bug #363: a hotel).
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Airport:
    code: str
    country: str  # ISO 3166 alpha-2
    words: str  # how it's said ("SFO")
    curb: str  # where Themi meets them: the address the drive goes to
    cell_lot: str = ""  # where to wait, when it has one
    cell_lot_minutes: int = 0  # from the lot to arrivals
    departures: str = ""  # FL6: the departures curb, where it's another address
    town: str = ""  # F111c: "Oakland airport"

    @property
    def departures_curb(self) -> str:
        return self.departures or self.curb


# Arrivals and cell phone lots; any other airport is its code and its name from the flight's
# reading, with no lot named.
AIRPORTS = {
    a.code: a
    for a in (
        Airport("SFO", "US", "SFO", "SFO Arrivals, San Francisco International Airport, CA",
                "the cell phone lot", 4,
                "SFO Departures, San Francisco International Airport, CA", "San Francisco"),
        Airport("OAK", "US", "OAK", "Oakland International Airport, Oakland, CA",
                "the cell phone lot", 3, town="Oakland"),
        Airport("SJC", "US", "SJC", "San Jose International Airport, San Jose, CA",
                "the cell phone lot", 4, town="San Jose"),
        Airport("LAX", "US", "LAX", "LAX Arrivals, Los Angeles International Airport, CA",
                "the cell phone waiting lot", 8,
                "LAX Departures, Los Angeles International Airport, CA", "Los Angeles"),
        Airport("SEA", "US", "SEA", "SEA Arrivals, Seattle-Tacoma International Airport, WA",
                "the cell phone lot", 4,
                "SEA Departures, Seattle-Tacoma International Airport, WA", "Seattle"),
        Airport("HNL", "US", "HNL", "Daniel K. Inouye International Airport, Honolulu, HI",
                "the cell phone lot", 5, town="Honolulu"),
    )
}  # fmt: skip

# F112a: where they are, to tell which are near home.
WHERE = {
    "SFO": (37.6213, -122.3790),
    "OAK": (37.7126, -122.2197),
    "SJC": (37.3639, -121.9289),
    "LAX": (33.9416, -118.4085),
    "SEA": (47.4502, -122.3088),
    "HNL": (21.3187, -157.9225),
}

ENDS_IN_AIRPORT = re.compile(r"\bairport\s*$", re.IGNORECASE)
SAID = re.compile(r"(?:the\s+)?(?P<name>.+?)(?:\s+(?:international\s+)?airport)", re.IGNORECASE)
WORDS_TOO = frozenset({"OAK", "SEA"})  # codes that are words: alone, only in capitals


def is_airport_name(text: str) -> bool:
    """ "Reno airport", "Napa County Airport": not "Airport Parking", nor "airport" alone."""
    return bool(ENDS_IN_AIRPORT.search(text)) and len(text.split()) > 1


def named_airport(text: str) -> Airport | None:
    """The airport a place they said is, by its code or its town."""
    said = " ".join(text.split())
    if (found := AIRPORTS.get(said.upper())) is not None:
        return found if said.isupper() or found.code not in WORDS_TOO else None
    m = SAID.fullmatch(said)
    if m is None:
        return None
    name = m.group("name").lower()
    return next((a for a in AIRPORTS.values() if name in (a.code.lower(), a.town.lower())), None)
