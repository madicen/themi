"""FD1: food orders from the delivery services' emails (the Food deliveries prompts).

A food order is a parcel with `kind = 'food'` (`Deliveries` keeps it). Two ways in:

- DoorDash, by an exact rule on the sender and subject: its drop-off email ("Details of
  your no-contact delivery from Chipotle Mexican Grill", from no-reply@doordash.com) is the
  order delivered at the email's arrival. FD3: its confirmation ("Order Confirmation for
  Alex from Chipotle Mexican Grill") is the order on its way, with the window from its one
  sentence "The estimated delivery time for your order is 6:03 PM - 6:17 PM"; without that
  sentence (a pickup order) it's nothing. Applied whatever the model said.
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
CONFIRMED = re.compile(r"\s*Order Confirmation for .+? from (?P<shop>.+?)\s*", re.I)  # FD3
ESTIMATE = re.compile(
    r"estimated delivery time for your order is\s+"
    r"(\d{1,2}):(\d{2})\s*([AP]M)\s*-\s*(\d{1,2}):(\d{2})\s*([AP]M)",
    re.I,
)
MAX_SHOP = 40


@dataclass(frozen=True)
class FoodOrder:
    shop: str  # "Chipotle Mexican Grill"
    status: str  # "delivered", or (FD3) "on_the_way"
    service: str  # "DoorDash"
    window_start: str = ""  # FD3: "18:03"
    window_end: str = ""


def service(address: str) -> str:
    """The delivery service an email address belongs to ("DoorDash"), or ""."""
    domain = str(address or "").rpartition("@")[2].strip().strip(">").lower()
    for known, name in SERVICES.items():
        if domain == known or domain.endswith("." + known):
            return name
    return ""


def _hhmm(hour: str, minute: str, half: str) -> str:
    h = int(hour) % 12 + (12 if half.upper() == "PM" else 0)
    return f"{h:02d}:{int(minute):02d}"


def window(text: str) -> tuple[str, str]:
    """FD3: the confirmation's estimated delivery time, as two 24-hour times; ("", "") when
    it gives none, or one that isn't a window on one day."""
    m = ESTIMATE.search(" ".join(str(text or "").split()))
    if m is None or int(m[1]) > 12 or int(m[4]) > 12 or int(m[2]) > 59 or int(m[5]) > 59:
        return "", ""
    start, end = _hhmm(m[1], m[2], m[3]), _hhmm(m[4], m[5], m[6])
    return (start, end) if start < end else ("", "")


def from_email(row: dict[str, Any]) -> FoodOrder | None:
    """The food order an email is about by an exact rule (DoorDash's drop-off and
    confirmation), or None."""
    if service(row.get("from_address") or "") != "DoorDash":
        return None
    subject = str(row.get("subject") or "")
    if m := DROP_OFF.fullmatch(subject):
        shop = " ".join(m["shop"].split())[:MAX_SHOP]
        return FoodOrder(shop, "delivered", "DoorDash") if shop else None
    if m := CONFIRMED.fullmatch(subject):
        shop = " ".join(m["shop"].split())[:MAX_SHOP]
        start, end = window(str(row.get("body_text") or ""))
        return FoodOrder(shop, "on_the_way", "DoorDash", start, end) if shop and start else None
    return None
