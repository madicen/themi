"""VA3: the readiness template, one item a line: `what | who | when | only if | checked by`.

Read here, apart from the trip itself, so the household setting can check a line as it's
saved without knowing about trips.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


class HasDays(Protocol):
    @property
    def days(self) -> int: ...


DEFAULT_TEMPLATE = (
    "Fill all the feeders | either | day before | empty house | feeders",
    "Change the sani-solution cartridge | either | 2 days before | sani won't last | sani",
    "Top up the litter granules | either | day before | granules due |",
    "Eat, freeze or toss fridge food best by during the trip | either | 2 days before | "
    "fridge food |",
    "Prep food for the trip | either | day before | |",
    "Run the dishwasher | either | leaving day | | dishwasher",
    "Take out the trash and recycling | either | leaving day | |",
    "Lock up: doors, windows, garage | either | leaving day | |",
    "Set the pet-sitter notes on the frame | either | day before | sitter |",
    "Oven off, fridge door shut | Themi | leaving day | | oven, fridge door",
    "Clothes for {days} days | each | packing | |",
    "Sleepwear and toiletries | each | packing | |",
    "Phone and charger | each | packing | |",
    "Headphones | each | packing | |",
)
WHO_WORDS = ("each", "either", "themi")
FIXED_CONDITIONS = ("empty house", "sitter", "drive", "fly")
CHECKS = ("feeders", "sani", "dishwasher", "oven", "fridge door")


@dataclass(frozen=True)
class Item:
    what: str
    who: str  # "each", "either", "themi", or a name
    days_before: int | None  # None: packing
    only_if: str
    checked_by: tuple[str, ...]

    @property
    def packing(self) -> bool:
        return self.days_before is None

    @property
    def key(self) -> str:
        return re.sub(r"[^a-z0-9]+", "-", self.what.lower()).strip("-")[:60]

    def title(self, trip: HasDays) -> str:
        return self.what.replace("{days}", str(trip.days))


def parse_item(line: str) -> Item:
    parts = [" ".join(p.split()) for p in line.split("|")]
    parts += [""] * (5 - len(parts))
    what, who, when, only_if, checked = parts[:5]
    if not what:
        raise ValueError(f"'{line}' has no item before the first |")
    who = who.lower() or "either"
    when = when.lower() or "day before"
    if when == "packing":
        days: int | None = None
    elif when in ("leaving day", "the day we leave", "on the day"):
        days = 0
    elif when in ("day before", "the day before"):
        days = 1
    elif found := re.fullmatch(r"(\d{1,2}) days? before", when):
        days = int(found.group(1))
    else:
        raise ValueError(
            f"'{what}': when is 'leaving day', 'day before', 'N days before' or 'packing'"
        )
    if days is None and who == "themi":
        raise ValueError(f"'{what}': packing is for each person or a name, not Themi")
    checks = tuple(c.strip().lower() for c in checked.split(",") if c.strip())
    if unknown := [c for c in checks if c not in CHECKS]:
        raise ValueError(f"'{what}': Themi can't check {', '.join(unknown)} (it checks "
                         f"{', '.join(CHECKS)})")  # fmt: skip
    return Item(what, who, days, only_if.lower(), checks)


def parse_template(lines: Sequence[str]) -> list[Item]:
    items = [parse_item(line) for line in lines if line.strip()]
    keys_seen: set[str] = set()
    for item in items:
        if item.key in keys_seen:
            raise ValueError(f"'{item.what}' is in the list twice")
        keys_seen.add(item.key)
    return items


# ----- VA11: the editor on the Trips page writes the same lines -------------------------

CONDITION_WORDS = {
    "": "Every trip",
    "empty house": "Nobody's home",
    "sitter": "A pet sitter's coming",
    "drive": "We're driving",
    "fly": "We're flying",
    "sani won't last": "The sani-solution won't last",
    "granules due": "The litter granules are due",
    "fridge food": "Fridge food is best by during the trip",
}
NIGHTS = (2, 3, 5, 7)
CHECK_WORDS = {
    "feeders": "Feeders full",
    "sani": "Sani-solution will last",
    "dishwasher": "Dishwasher ran",
    "oven": "Oven off",
    "fridge door": "Fridge door shut",
}


def condition_words(rule: str) -> str:
    """How the page says an "only if": "Nobody's home", "3 nights or more"."""
    if rule in CONDITION_WORDS:
        return CONDITION_WORDS[rule]
    if found := re.fullmatch(r"(\d+)\+? nights?", rule):
        return f"{found.group(1)} nights or more"
    return rule[:1].upper() + rule[1:]


def when_words(days: int | None) -> str:
    """The `when` part of a line for a number of days before leaving (None: packing)."""
    if days is None:
        return "packing"
    return {0: "leaving day", 1: "day before"}.get(days, f"{days} days before")


def line_of(item: Item) -> str:
    """The template line for an item, as `parse_item` reads it back."""
    who = "Themi" if item.who == "themi" else item.who
    parts = (item.what, who, when_words(item.days_before), item.only_if, ", ".join(item.checked_by))
    return " ".join(" | ".join(parts).split()).rstrip(" |")
