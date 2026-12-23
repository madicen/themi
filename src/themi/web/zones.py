"""WS11: a time zone as a place name ("Los Angeles (America)"), and back.

The household keeps an IANA zone (`America/Los_Angeles`); people see and type the place.
"""

from __future__ import annotations

from functools import cache
from zoneinfo import available_timezones

REGIONS = ("Africa", "America", "Antarctica", "Asia", "Atlantic", "Australia", "Europe",
           "Indian", "Pacific")  # fmt: skip


def place_of(zone: str) -> str:
    """`America/Los_Angeles` -> "Los Angeles (America)"; `America/Argentina/Salta` ->
    "Salta (Argentina)"; anything else as it is ("UTC")."""
    parts = zone.split("/")
    if len(parts) < 2:
        return zone
    return f"{parts[-1].replace('_', ' ')} ({parts[-2].replace('_', ' ')})"


@cache
def places() -> dict[str, str]:
    """Every place name, to its zone, in the order a list shows them."""
    zones = sorted(z for z in available_timezones() if z.split("/")[0] in REGIONS)
    return {place_of(z): z for z in [*zones, "UTC"]}


def zone_of(text: str) -> str:
    """The zone a place name (or a zone itself) stands for; the text as it was when it's
    neither, for the store to refuse in its own words."""
    text = " ".join(text.split())
    if text in places().values():
        return text
    found = places().get(text)
    if found is not None:
        return found
    folded = {p.casefold(): z for p, z in places().items()}
    if (hit := folded.get(text.casefold())) is not None:
        return hit
    by_city = [z for p, z in places().items() if p.split(" (")[0].casefold() == text.casefold()]
    return by_city[0] if len(by_city) == 1 else text
