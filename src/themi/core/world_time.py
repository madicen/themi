"""The time somewhere else (F66c, Erin's bug #297: "What time is it in Colorado?" got
7:56 pm at 5:56 pm Pacific; Colorado is on Mountain time, an hour ahead).

`time_in` works it out from `themi.clock` and `zoneinfo`, never the model's sums. Places
are an offline table: the US states and DC (the main zone of a state with two, and it says
so), a set of big cities, and IANA zone names. A place it doesn't know is said plainly.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from zoneinfo import ZoneInfoNotFoundError, available_timezones

from themi import clock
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

CITIES: dict[str, str] = {
    # US
    "new york city": "America/New_York", "nyc": "America/New_York",
    "boston": "America/New_York", "philadelphia": "America/New_York",
    "miami": "America/New_York", "atlanta": "America/New_York",
    "orlando": "America/New_York", "pittsburgh": "America/New_York",
    "charlotte": "America/New_York", "baltimore": "America/New_York",
    "detroit": "America/Detroit", "cleveland": "America/New_York",
    "columbus": "America/New_York", "indianapolis": "America/Indiana/Indianapolis",
    "chicago": "America/Chicago", "houston": "America/Chicago",
    "dallas": "America/Chicago", "austin": "America/Chicago",
    "san antonio": "America/Chicago", "new orleans": "America/Chicago",
    "nashville": "America/Chicago", "memphis": "America/Chicago",
    "minneapolis": "America/Chicago", "st. louis": "America/Chicago",
    "st louis": "America/Chicago", "kansas city": "America/Chicago",
    "milwaukee": "America/Chicago", "omaha": "America/Chicago",
    "denver": "America/Denver", "boulder": "America/Denver",
    "colorado springs": "America/Denver", "salt lake city": "America/Denver",
    "albuquerque": "America/Denver", "el paso": "America/Denver",
    "boise": "America/Boise", "phoenix": "America/Phoenix",
    "tucson": "America/Phoenix", "las vegas": "America/Los_Angeles",
    "los angeles": "America/Los_Angeles", "la": "America/Los_Angeles",
    "san francisco": "America/Los_Angeles", "san diego": "America/Los_Angeles",
    "san jose": "America/Los_Angeles", "palo alto": "America/Los_Angeles",
    "sacramento": "America/Los_Angeles", "seattle": "America/Los_Angeles",
    "portland": "America/Los_Angeles", "anchorage": "America/Anchorage",
    "honolulu": "Pacific/Honolulu",
    # The Americas
    "toronto": "America/Toronto", "montreal": "America/Toronto",
    "ottawa": "America/Toronto", "vancouver": "America/Vancouver",
    "calgary": "America/Edmonton", "edmonton": "America/Edmonton",
    "winnipeg": "America/Winnipeg", "halifax": "America/Halifax",
    "mexico city": "America/Mexico_City", "cancun": "America/Cancun",
    "bogota": "America/Bogota", "lima": "America/Lima",
    "santiago": "America/Santiago", "buenos aires": "America/Argentina/Buenos_Aires",
    "sao paulo": "America/Sao_Paulo", "rio de janeiro": "America/Sao_Paulo",
    # Europe and Africa
    "london": "Europe/London", "edinburgh": "Europe/London",
    "dublin": "Europe/Dublin", "lisbon": "Europe/Lisbon",
    "paris": "Europe/Paris", "madrid": "Europe/Madrid",
    "barcelona": "Europe/Madrid", "rome": "Europe/Rome",
    "milan": "Europe/Rome", "berlin": "Europe/Berlin",
    "munich": "Europe/Berlin", "amsterdam": "Europe/Amsterdam",
    "brussels": "Europe/Brussels", "zurich": "Europe/Zurich",
    "vienna": "Europe/Vienna", "prague": "Europe/Prague",
    "copenhagen": "Europe/Copenhagen", "stockholm": "Europe/Stockholm",
    "oslo": "Europe/Oslo", "helsinki": "Europe/Helsinki",
    "warsaw": "Europe/Warsaw", "athens": "Europe/Athens",
    "istanbul": "Europe/Istanbul", "kyiv": "Europe/Kyiv",
    "moscow": "Europe/Moscow", "cairo": "Africa/Cairo",
    "johannesburg": "Africa/Johannesburg", "cape town": "Africa/Johannesburg",
    "lagos": "Africa/Lagos", "nairobi": "Africa/Nairobi",
    # Asia and the Pacific
    "dubai": "Asia/Dubai", "tel aviv": "Asia/Jerusalem",
    "jerusalem": "Asia/Jerusalem", "mumbai": "Asia/Kolkata",
    "delhi": "Asia/Kolkata", "new delhi": "Asia/Kolkata",
    "bangalore": "Asia/Kolkata", "bengaluru": "Asia/Kolkata",
    "bangkok": "Asia/Bangkok", "singapore": "Asia/Singapore",
    "kuala lumpur": "Asia/Kuala_Lumpur", "jakarta": "Asia/Jakarta",
    "manila": "Asia/Manila", "hong kong": "Asia/Hong_Kong",
    "shanghai": "Asia/Shanghai", "beijing": "Asia/Shanghai",
    "taipei": "Asia/Taipei", "seoul": "Asia/Seoul",
    "tokyo": "Asia/Tokyo", "osaka": "Asia/Tokyo",
    "sydney": "Australia/Sydney", "melbourne": "Australia/Melbourne",
    "brisbane": "Australia/Brisbane", "perth": "Australia/Perth",
    "auckland": "Pacific/Auckland",
}  # fmt: skip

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


def find_place(said: str) -> Place | None:
    """The place `said` names, or None. "Colorado", "denver", "America/Denver"."""
    name = said.strip().rstrip("?.!").strip()
    key = " ".join(_CLEAN.sub("", name.lower()).split())
    key = key.removesuffix(" state") if key != "washington state" else key
    for suffix in (", usa", ", us", " usa"):
        key = key.removesuffix(suffix)
    if key in STATES:
        zone, other = STATES[key]
        return Place(name, zone, other)
    if key in CITIES:
        return Place(name, CITIES[key])
    if key in COUNTRIES:
        return Place(name, COUNTRIES[key])
    city = key.split(",")[0].strip()
    if city in CITIES:
        return Place(name, CITIES[city])
    zone = _ZONES.get(key.replace(" ", "_"))
    return Place(name, zone) if zone else None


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
    place = find_place(str(args.get("place") or ""))
    if place is None:
        return (
            f"I don't know which time zone {args.get('place') or 'that'} is in. Say so; never "
            "guess a time. They can name a nearby big city or the state."
        )
    family = ctx.services.store.get_family()
    return time_words(place, family.timezone if family else "UTC")
