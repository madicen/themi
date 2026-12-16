"""A stop on the way to an event (RS3, the Themi Route Stops Plan).

"We need to get gas on the way": the kind of stop is found from their words (`kind_for`), the
stations along the drive come from TomTom's along-route search (RS2), and `choose_stations`
picks one (or the best three, when they asked for options):

1. drop a station that's closed when they'd reach it (when its hours are known), and the
   brands they avoid;
2. sort by the time it adds, fewest first;
3. a preferred brand wins if it adds no more than `PREFER_WITHIN` over the best;
4. none within `MAX_DETOUR`: none (Themi says so; it never makes one up).

Brands to prefer and avoid, and the minutes at the stop, follow whoever the event's calendar
belongs to: a family-calendar event uses the family's (`RouteStopSettings`, the travel
module's page), a personal event that person's (`TravelPreferences`, My settings), falling back
to the family's where they've left one blank.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import ClassVar

from pydantic import Field, field_validator

from themi.accounts.household import HouseholdSettings
from themi.accounts.setting import setting
from themi.connectors.travel import Place, Station

CARPOOL = "carpool"  # KS7: a child picked up on the way to her activity (not a search kind)
MAX_DETOUR = timedelta(minutes=8)
PREFER_WITHIN = timedelta(minutes=3)
OPTIONS = 3


@dataclass(frozen=True)
class StopKind:
    name: str  # "gas"
    noun: str  # "gas", as in "gas at the Shell on Oak St"
    words: re.Pattern[str]
    filters: dict[str, str]  # TomTom's along-route search filters (RS2 Notes)
    minutes: int  # at the stop, unless their settings say otherwise


KINDS: tuple[StopKind, ...] = (
    StopKind(
        "gas",
        "gas",
        re.compile(r"\b(gas|fuel|petrol|fill(ing)? up|gas station|filling station)\b", re.I),
        {"fuelSet": "Petrol"},
        10,
    ),
)


def kind_for(words: str) -> StopKind | None:
    """The stop kind their words mean ("gas", "fill up", "a gas station"), or None."""
    return next((k for k in KINDS if k.words.search(words or "")), None)


def kind_named(name: str) -> StopKind | None:
    return next((k for k in KINDS if k.name == name), None)


# F80e (bug #324): a stop named with no kind words is gas only when it names a fuel brand
# (theirs to prefer or avoid, or one of these); "CVS" or "the pharmacy" is an errand.
FUEL_BRANDS = (
    "shell", "chevron", "arco", "76", "mobil", "exxon", "bp", "valero", "texaco", "sinclair",
    "speedway", "circle k", "marathon", "citgo", "sunoco", "phillips 66", "conoco", "union 76",
)  # fmt: skip


def kind_of_named(words: str, prefs: StopPrefs | None = None) -> StopKind | None:
    """The kind a stop's words mean: their kind words ("gas"), else gas for a fuel brand
    ("the Shell on Oak"), else None (an errand: its own event, not a stop on the way)."""
    kind = kind_for(words)
    if kind is not None:
        return kind
    plain = " ".join(re.sub(r"[^\w ]", " ", (words or "").lower()).split())
    said = f" {plain} "
    brands = FUEL_BRANDS + tuple(
        b.lower() for b in ((prefs.preferred + prefs.avoided) if prefs else ())
    )
    return KINDS[0] if any(f" {b} " in said for b in brands) else None


@dataclass(frozen=True)
class KeptStop:
    """A stop kept with an event (`travel_plans`)."""

    kind: str
    name: str  # "Shell"
    address: str  # "400 Oak St, Springfield"
    place: Place
    minutes: int

    @property
    def short(self) -> str:
        """ "Shell, Oak St": the name and the street without its number."""
        street = self.address.split(",")[0].strip()
        street = re.sub(r"^\d+[A-Za-z]?\s+", "", street)
        if not street or street.lower() == self.name.lower():
            return self.name
        return f"{self.name}, {street}"

    @property
    def spoken(self) -> str:
        """ "the Shell on Oak St", for a sentence."""
        if self.kind == CARPOOL:  # KS7: "Maya", picked up on the way
            return self.name
        name, _, street = self.short.partition(", ")
        return f"the {name} on {street}" if street else f"the {name}"

    @property
    def words(self) -> str:
        """ "plus gas at the Shell on Oak St": after a drive's minutes."""
        if self.kind == CARPOOL:  # KS7: "plus picking up Maya"
            return f"plus picking up {self.name}"
        return f"plus {self.noun} at {self.spoken}"

    @property
    def noun(self) -> str:
        found = kind_named(self.kind)
        return found.noun if found else "a stop"


@dataclass(frozen=True)
class StopPrefs:
    preferred: tuple[str, ...]
    avoided: tuple[str, ...]
    minutes: int


def brand_list(value: tuple[str, ...]) -> tuple[str, ...]:
    kept: dict[str, str] = {}
    for line in value:
        for part in line.split(","):
            name = " ".join(part.split())
            if name:
                kept.setdefault(name.lower(), name)
    return tuple(kept.values())


class RouteStopSettings(HouseholdSettings):
    """RS3: the family's gas stops, for family-calendar events and as everyone's default."""

    module: ClassVar[str] = "travel"
    row_title: ClassVar[str] = "Gas stops on the way"
    gas_brands_preferred: tuple[str, ...] = Field(
        default=(), title="Gas brands we prefer", description="One per line (Costco, Shell)."
    )
    gas_brands_avoided: tuple[str, ...] = Field(
        default=(), title="Gas brands we avoid", description="One per line."
    )
    minutes_at_the_pump: int = setting(10, "Minutes at the pump", unit="minutes", low=1, high=60)

    def said(self) -> str:
        return ", ".join(self.gas_brands_preferred) or "Any gas station"

    @field_validator("gas_brands_preferred", "gas_brands_avoided")
    @classmethod
    def _brands(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return brand_list(value)

    @field_validator("minutes_at_the_pump")
    @classmethod
    def _minutes(cls, value: int) -> int:
        if not 1 <= value <= 60:
            raise ValueError("between 1 and 60 minutes")
        return value


def stop_prefs(
    family: RouteStopSettings,
    person: tuple[tuple[str, ...], tuple[str, ...], int] | None,
) -> StopPrefs:
    """The settings an event uses: the family's, or (`person`: their preferred and avoided
    brands, minutes at the pump, 0 for the family's) theirs, blanks from the family's."""
    if person is None:
        return StopPrefs(
            family.gas_brands_preferred, family.gas_brands_avoided, family.minutes_at_the_pump
        )
    preferred, avoided, minutes = person
    return StopPrefs(
        preferred or family.gas_brands_preferred,
        avoided or family.gas_brands_avoided,
        minutes or family.minutes_at_the_pump,
    )


FILLER = re.compile(
    r"\b(a|an|the|any|some|nearest|closest|cheapest|on|the way|way|along|stop|station|"
    r"to|get|grab|need|we|us|first|before|please|there|for|at|up)\b",
    re.I,
)


def is_generic(words: str) -> bool:
    """ "gas", "a gas station", "fill up on the way": a kind, no particular place."""
    kind = kind_for(words)
    if kind is None:
        return False
    rest = FILLER.sub(" ", kind.words.sub(" ", words))
    return not re.sub(r"[^\w]", "", rest)


def named_part(words: str) -> str:
    """ "the Costco" → "Costco"; "Shell on Oak" stays (a place they named)."""
    kind = kind_for(words)
    rest = FILLER.sub(" ", kind.words.sub(" ", words) if kind else words)
    return " ".join(rest.split())


def matches(station: Station, brands: tuple[str, ...]) -> bool:
    return _matches(station, brands)


def _matches(station: Station, brands: tuple[str, ...]) -> bool:
    names = {station.name.lower(), station.brand.lower()} - {""}
    return any(b.lower() in names or any(b.lower() in n.split() for n in names) for b in brands)


def choose_stations(
    found: list[Station], prefs: StopPrefs, reach_at: datetime | None, *, options: bool = False
) -> list[Station]:
    """The station to use (one), or with `options` the best three; [] for none. `reach_at`:
    when they'd get there, local and naive, as the stations' hours are."""
    most = int(MAX_DETOUR.total_seconds())
    usable = [
        s
        for s in found
        if s.extra_seconds <= most
        and not _matches(s, prefs.avoided)
        and (reach_at is None or s.open_at(reach_at) is not False)
    ]
    usable.sort(key=lambda s: s.extra_seconds)
    if not usable:
        return []
    best = usable[0]
    within = best.extra_seconds + int(PREFER_WITHIN.total_seconds())
    liked = [s for s in usable if _matches(s, prefs.preferred) and s.extra_seconds <= within]
    if liked:
        usable = [liked[0], *(s for s in usable if s is not liked[0])]
    return usable[:OPTIONS] if options else usable[:1]


def kept_from(row: dict[str, object]) -> KeptStop | None:
    """The stop on a `travel_plans` row, or None."""
    if not row.get("stop_kind") or row.get("stop_lat") is None or row.get("stop_lon") is None:
        return None
    return KeptStop(
        str(row["stop_kind"]),
        str(row["stop_name"]),
        str(row["stop_address"]),
        Place(float(str(row["stop_lat"])), float(str(row["stop_lon"]))),
        int(str(row["stop_minutes"] or 0)),
    )


def as_kept(kind: StopKind, station: Station, minutes: int) -> KeptStop:
    address = station.address or station.name
    return KeptStop(kind.name, station.name, address, station.place, minutes)


__all__ = [
    "CARPOOL",
    "FUEL_BRANDS",
    "KINDS",
    "KeptStop",
    "RouteStopSettings",
    "StopKind",
    "StopPrefs",
    "as_kept",
    "brand_list",
    "choose_stations",
    "is_generic",
    "kept_from",
    "kind_for",
    "kind_named",
    "kind_of_named",
    "matches",
    "named_part",
    "stop_prefs",
]
