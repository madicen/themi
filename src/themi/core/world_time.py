"""The time somewhere else (F66c, Erin's bug #297: "What time is it in Colorado?" got
7:56 pm at 5:56 pm Pacific; Colorado is on Mountain time, an hour ahead).

`time_in` works it out from `themi.clock` and `zoneinfo`, never the model's sums. The US
states and DC (the main zone of a state with two, and it says so), a few countries and IANA
zone names answer at once, offline. Anything else, a city or a town, is found on the map
(F66h: the travel module's geocoder, cached in `geocodes`) and its zone read offline from
that point with `tzfpy`. A place it can't find is said plainly, never guessed.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Protocol
from zoneinfo import ZoneInfoNotFoundError, available_timezones

from tzfpy import get_tz

from themi import clock
from themi.core import keys
from themi.core.tools import ToolContext, tool
from themi.localtime import to_local

# State: (zone, the part of the state on another zone, or "").
STATES: dict[str, tuple[str, str]] = {
    "alabama": ("America/Chicago", ""),
    "alaska": ("America/Anchorage", "the far western Aleutians are an hour behind"),
    "arizona": ("America/Phoenix", "the Navajo Nation keeps daylight time"),
    "arkansas": ("America/Chicago", ""),
    "california": ("America/Los_Angeles", ""),
    "colorado": ("America/Denver", ""),
    "connecticut": ("America/New_York", ""),
    "delaware": ("America/New_York", ""),
    "district of columbia": ("America/New_York", ""),
    "washington dc": ("America/New_York", ""),
    "washington d.c.": ("America/New_York", ""),
    "dc": ("America/New_York", ""),
    "florida": ("America/New_York", "the western panhandle is on Central time"),
    "georgia": ("America/New_York", ""),
    "hawaii": ("Pacific/Honolulu", ""),
    "idaho": ("America/Boise", "the northern panhandle is on Pacific time"),
    "illinois": ("America/Chicago", ""),
    "indiana": ("America/Indiana/Indianapolis", "a few western counties are on Central time"),
    "iowa": ("America/Chicago", ""),
    "kansas": ("America/Chicago", "a few western counties are on Mountain time"),
    "kentucky": ("America/New_York", "the western half is on Central time"),
    "louisiana": ("America/Chicago", ""),
    "maine": ("America/New_York", ""),
    "maryland": ("America/New_York", ""),
    "massachusetts": ("America/New_York", ""),
    "michigan": ("America/Detroit", "four western Upper Peninsula counties are on Central time"),
    "minnesota": ("America/Chicago", ""),
    "mississippi": ("America/Chicago", ""),
    "missouri": ("America/Chicago", ""),
    "montana": ("America/Denver", ""),
    "nebraska": ("America/Chicago", "the western part is on Mountain time"),
    "nevada": ("America/Los_Angeles", ""),
    "new hampshire": ("America/New_York", ""),
    "new jersey": ("America/New_York", ""),
    "new mexico": ("America/Denver", ""),
    "new york": ("America/New_York", ""),
    "north carolina": ("America/New_York", ""),
    "north dakota": ("America/Chicago", "the southwest is on Mountain time"),
    "ohio": ("America/New_York", ""),
    "oklahoma": ("America/Chicago", ""),
    "oregon": ("America/Los_Angeles", "most of Malheur County is on Mountain time"),
    "pennsylvania": ("America/New_York", ""),
    "rhode island": ("America/New_York", ""),
    "south carolina": ("America/New_York", ""),
    "south dakota": ("America/Chicago", "the western half is on Mountain time"),
    "tennessee": ("America/Chicago", "East Tennessee is on Eastern time"),
    "texas": ("America/Chicago", "El Paso and the far west are on Mountain time"),
    "utah": ("America/Denver", ""),
    "vermont": ("America/New_York", ""),
    "virginia": ("America/New_York", ""),
    "washington state": ("America/Los_Angeles", ""),
    "washington": ("America/Los_Angeles", ""),
    "west virginia": ("America/New_York", ""),
    "wisconsin": ("America/Chicago", ""),
    "wyoming": ("America/Denver", ""),
    "puerto rico": ("America/Puerto_Rico", ""),
}

COUNTRIES: dict[str, str] = {
    "england": "Europe/London", "uk": "Europe/London", "united kingdom": "Europe/London",
    "scotland": "Europe/London", "ireland": "Europe/Dublin", "france": "Europe/Paris",
    "spain": "Europe/Madrid", "portugal": "Europe/Lisbon", "italy": "Europe/Rome",
    "germany": "Europe/Berlin", "netherlands": "Europe/Amsterdam",
    "switzerland": "Europe/Zurich", "greece": "Europe/Athens", "turkey": "Europe/Istanbul",
    "israel": "Asia/Jerusalem", "india": "Asia/Kolkata", "japan": "Asia/Tokyo",
    "korea": "Asia/Seoul", "south korea": "Asia/Seoul", "china": "Asia/Shanghai",
    "taiwan": "Asia/Taipei", "philippines": "Asia/Manila", "thailand": "Asia/Bangkok",
    "new zealand": "Pacific/Auckland", "egypt": "Africa/Cairo", "kenya": "Africa/Nairobi",
}  # fmt: skip

_ZONES = {z.lower(): z for z in available_timezones()}
_CLEAN = re.compile(r"^(?:the\s+)?|[?.!]+$")


@dataclass(frozen=True)
class Place:
    name: str
    zone: str
    other_part: str = ""  # a state on two zones: the part that isn't
    on_map: bool = False  # F66h: found on the map, not in the tables


class Point(Protocol):
    @property
    def lat(self) -> float: ...
    @property
    def lon(self) -> float: ...


# F66h: where a place is on the map (the travel module's cached geocoder), or None
Finder = Callable[[str], Awaitable[Point | None]]


def find_place(said: str) -> Place | None:
    """The place `said` names from the tables, or None. "Colorado", "japan", "America/Denver"."""
    name = said.strip().rstrip("?.!").strip()
    key = " ".join(_CLEAN.sub("", name.lower()).split())
    key = key.removesuffix(" state") if key != "washington state" else key
    for suffix in (", usa", ", us", " usa"):
        key = key.removesuffix(suffix)
    if key in STATES:
        zone, other = STATES[key]
        return Place(name, zone, other)
    if key in COUNTRIES:
        return Place(name, COUNTRIES[key])
    zone = _ZONES.get(key.replace(" ", "_"))
    return Place(name, zone) if zone else None


def zone_at(lat: float, lon: float) -> str | None:
    """The IANA zone at a point, offline (`tzfpy`), or None."""
    return get_tz(lon, lat) or None


async def locate(said: str, find: Finder | None) -> Place | None:
    """The tables first; else the map, then the zone at the point it found (F66h)."""
    place = find_place(said)
    if place is not None or find is None:
        return place
    name = said.strip().rstrip("?.!").strip()
    if not name:
        return None
    point = await find(name)
    zone = zone_at(point.lat, point.lon) if point is not None else None
    return Place(name, zone, on_map=True) if zone else None


def map_note(place: Place) -> str:
    """What a place found on the map adds, so the wrong "Portland" can be corrected."""
    if place.zone.startswith("Etc/"):
        return " (Found on the map.)"
    where = place.zone.rsplit("/", 1)[-1].replace("_", " ")
    return (
        f" (Found on the map, on {where} time. If they might mean another {place.name}, ask which.)"
    )


def time_words(place: Place, home_zone: str) -> str:
    """ "In Colorado it's 6:56 pm, Saturday 28 November (an hour ahead of home)."."""
    try:
        there = to_local(clock.now(), place.zone)
        here = to_local(clock.now(), home_zone)
    except ZoneInfoNotFoundError:
        return f"I don't know the time zone for {place.name}."
    hour = there.strftime("%I:%M %p").lstrip("0").lower()
    day = there.strftime("%A %d %B").replace(" 0", " ")
    offsets = (there.utcoffset(), here.utcoffset())
    gap = ""
    if None not in offsets:
        minutes = int((offsets[0] - offsets[1]).total_seconds() // 60)  # type: ignore[operator]
        gap = f" ({_gap(minutes)})"
    other = f" Not everywhere there: {place.other_part}." if place.other_part else ""
    return f"In {place.name} it's {hour}, {day}{gap}.{other}"


def _gap(minutes: int) -> str:
    if minutes == 0:
        return "the same time as home"
    hours, rest = divmod(abs(minutes), 60)
    size = {1: "an hour"}.get(hours, f"{hours} hours") if hours else ""
    if rest:
        size = f"{size} and {rest} minutes" if size else f"{rest} minutes"
    return f"{size} {'ahead of' if minutes > 0 else 'behind'} home"


@tool(
    "time_in",
    "The time and day right now in another place: a US state, a city, a country or a time "
    "zone name. Always use this for the time anywhere but home; never work it out yourself. "
    "Say its answer as it is.",
    {"place": {"type": "string", "description": "The place as they said it, e.g. 'Colorado'."}},
)
async def time_in(ctx: ToolContext, args: dict[str, Any]) -> str:
    travel = ctx.services.maybe(keys.travel)
    place = await locate(str(args.get("place") or ""), travel.place if travel else None)
    if place is None:
        return (
            f"I don't know which time zone {args.get('place') or 'that'} is in. Say so; never "
            "guess a time. They can name the state or country."
        )
    family = ctx.services.store.get_family()
    words = time_words(place, family.timezone if family else "UTC")
    return words + map_note(place) if place.on_map else words
