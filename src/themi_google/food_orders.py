"""FD1: food orders from the delivery services' emails (the Food deliveries prompts).

A food order is a parcel with `kind = 'food'` (`Deliveries` keeps it). Two ways in:

- DoorDash, by an exact rule on the sender and subject only: its drop-off email ("Details
  of your no-contact delivery from Chipotle Mexican Grill", from no-reply@doordash.com)
  is the order delivered at the email's arrival. Applied whatever the model said.
- The other services (their emails' wording isn't known yet): the triage model's `food`
  flag on a parcel, taken only from a sender in `SERVICES` and only when delivered.

Only the restaurant's name is kept: never the items, the total, the Dasher, the address or
the photo link.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

FOOD = "food"
PARCEL = "parcel"

# A sender's domain (or a subdomain of it) to the service's name.
SERVICES = {
    "doordash.com": "DoorDash",
    "ubereats.com": "Uber Eats",
    "uber.com": "Uber Eats",
    "grubhub.com": "Grubhub",
    "seamless.com": "Seamless",
    "postmates.com": "Postmates",
    "trycaviar.com": "Caviar",
    "instacart.com": "Instacart",
    "gopuff.com": "Gopuff",
}

# "no-contact" is what every order on the Pi said; a hand-it-to-me order's subject without
# it is a guess (FD4 checks it with a real one).
DROP_OFF = re.compile(r"\s*Details of your (?:no-contact )?delivery from (?P<shop>.+?)\s*", re.I)
MAX_SHOP = 40


@dataclass(frozen=True)
class FoodOrder:
    shop: str  # "Chipotle Mexican Grill"
    status: str  # "delivered" (FD3: "on_the_way")
    service: str  # "DoorDash"


def service(address: str) -> str:
    """The delivery service an email address belongs to ("DoorDash"), or ""."""
    domain = str(address or "").rpartition("@")[2].strip().strip(">").lower()
    for known, name in SERVICES.items():
        if domain == known or domain.endswith("." + known):
            return name
    return ""


def from_email(row: dict[str, Any]) -> FoodOrder | None:
    """The food order an email is about by an exact rule (DoorDash's drop-off), or None."""
    if service(row.get("from_address") or "") != "DoorDash":
        return None
    m = DROP_OFF.fullmatch(str(row.get("subject") or ""))
    if m is None:
        return None
    shop = " ".join(m["shop"].split())[:MAX_SHOP]
    return FoodOrder(shop, "delivered", "DoorDash") if shop else None
