"""KB8: the baby's supplies. Diapers, wipes and formula bought in an order or on a receipt
become household staples while a child is in the Baby stage, so the pantry's prediction adds
them to the grocery list before they run out, as it does every staple. Only the items: no
child data goes into the pantry or the list."""

from __future__ import annotations

import re

from themi_home.baby import BabyLogs
from themi_home.pantry import Pantry

# Always the baby's...
SURE = re.compile(r"\b(?:diapers?|nappy|nappies|pull-?ups|swaddlers)\b", re.IGNORECASE)
# ...and these only with a baby word or brand ("baby wipes", not "disinfecting wipes";
# "infant formula", not "Formula 409").
MAYBE = re.compile(r"\b(?:wipes|formula)\b", re.IGNORECASE)
BABY = re.compile(
    r"\b(?:baby|infant|newborn|toddler|sensitive|pampers|huggies|waterwipes|similac|enfamil|"
    r"gerber|kendamil|bobbie)\b",
    re.IGNORECASE,
)


def is_baby_supply(name: str) -> bool:
    return bool(SURE.search(name) or (MAYBE.search(name) and BABY.search(name)))


class BabySupplies:
    def __init__(self, logs: BabyLogs, pantry: Pantry) -> None:
        self.logs = logs
        self.pantry = pantry

    def install(self) -> None:
        self.pantry.purchase_listeners.append(self.bought)

    def bought(self, names: list[str]) -> list[str]:
        """The baby supplies in what was just bought, made staples. Returns the new ones."""
        if not self.logs.babies():
            return []
        return [n for n in names if n and is_baby_supply(n) and self.pantry.add_staple(n)]
