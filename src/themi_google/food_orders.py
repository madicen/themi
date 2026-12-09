"""FD1: food orders from the delivery services' emails (the Food deliveries prompts).

A food order is a parcel with `kind = 'food'` (`Deliveries` keeps it). Two ways in:

- DoorDash, by an exact rule on the sender and subject: its drop-off email ("Details of
  your no-contact delivery from Chipotle Mexican Grill", from no-reply@doordash.com) is the
  order delivered at the email's arrival. FD3: its confirmation ("Order Confirmation for
  Alex from Chipotle Mexican Grill") is the order on its way, with the window from its one
  sentence "The estimated delivery time for your order is 6:03 PM - 6:17 PM"; without that
  sentence (a pickup order) it's nothing. Applied whatever the model said.
- FD5: Safeway, by an exact rule on the sender and its four subjects (placed, ready, on its
  way, delivered), with the delivery day and window and the order number read from the body
  by fixed patterns. Safeway is `RULE_ONLY`: the model's parcels from its senders are never
  kept, so a rating or a promotion never makes an order. The order number only ties the
  four emails together; it is never shown or given to a model.
- The other services (their emails' wording isn't known yet): the triage model's `food`
  flag on a parcel, taken only from a sender in `SERVICES` and only when delivered.

Only the restaurant's name is kept: never the items, the total, the Dasher, the address or
the photo link.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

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
    "safeway.com": "Safeway",  # FD5: p.safeway.com, status.safeway.com
}
RULE_ONLY = frozenset({"Safeway"})  # FD5: only the exact rule counts, never the model
GROCERS = frozenset({"Safeway"})  # FD5, FD6: services whose orders are groceries, not a meal
SUPPORT = {"Safeway": "1-877-505-4040"}  # FD6: from Safeway's emails; never read from one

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

# FD5: Safeway's subjects, as on the Pi from 2026-11-03 to 2026-12-09 (three orders).
SAFEWAY = "Safeway"
SAFEWAY_SUBJECTS = {
    "your delivery order has been placed.": "on_the_way",
    "your delivery order is ready!": "on_the_way",
    "your safeway order is on its way": "out_for_delivery",
    "your order has been delivered!": "delivered",
}
MONTHS = {
    name: n
    for n, names in enumerate(
        [("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"),
         ("may",), ("jun", "june"), ("jul", "july"), ("aug", "august"),
         ("sep", "sept", "september"), ("oct", "october"), ("nov", "november"),
         ("dec", "december")],
        start=1,
    )
    for name in names
}  # fmt: skip
# "Delivery Date & Time Tuesday, November 03, 2026 9:00 AM - 10:00 AM" ("Tuesday November
# 03", "Tuesday, Nov 03" in the other emails)
WHEN = re.compile(
    r"Delivery Date & Time\s+(?:[A-Za-z]+,?\s+)?([A-Za-z]+)\.?\s+(\d{1,2}),\s*(\d{4})\s+"
    r"(\d{1,2}):(\d{2})\s*([AP]M)\s*-\s*(\d{1,2}):(\d{2})\s*([AP]M)",
    re.I,
)
# "Order: #196074793", "Order Number: #196074793", "Order #196074793", "Order Number # 196074793"
ORDER_NUMBER = re.compile(r"\bOrder(?: Number)?:?\s*#\s*(\d{5,})", re.I)
DELIVERED_AT = re.compile(r"Your order was delivered at (\d{1,2}):(\d{2})\s*([AP]M)\b", re.I)


@dataclass(frozen=True)
class FoodOrder:
    shop: str  # "Chipotle Mexican Grill"
    status: str  # "delivered", or (FD3) "on_the_way"
    service: str  # "DoorDash"
    window_start: str = ""  # FD3: "18:03"
    window_end: str = ""
    day: date | None = None  # FD5: the delivery day the email gives (None: the email's own)
    order_number: str = ""  # FD5: Safeway's, to tie its emails together; never shown
    delivered_at: datetime | None = None  # FD5: the time the delivered email states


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


def _clock(hour: str, minute: str, half: str) -> str:
    if not 1 <= int(hour) <= 12 or int(minute) > 59:
        return ""
    return _hhmm(hour, minute, half)


def safeway_when(text: str) -> tuple[date, str, str] | None:
    """FD5: the day and window of Safeway's "Delivery Date & Time" line, or None when it
    has none, or one that isn't a window on one day."""
    m = WHEN.search(" ".join(str(text or "").split()))
    if m is None or (month := MONTHS.get(m[1].lower())) is None:
        return None
    try:
        day = date(int(m[3]), month, int(m[2]))
    except ValueError:
        return None
    start, end = _clock(m[4], m[5], m[6]), _clock(m[7], m[8], m[9])
    return (day, start, end) if start and end and start < end else None


def _safeway(row: dict[str, Any], tz: ZoneInfo) -> FoodOrder | None:
    status = SAFEWAY_SUBJECTS.get(" ".join(str(row.get("subject") or "").split()).lower())
    if status is None:
        return None
    text = " ".join(str(row.get("body_text") or "").split())
    number = ORDER_NUMBER.search(text)
    if number is None:
        return None
    if status == "delivered":
        received = datetime.fromisoformat(row["received_at"]).astimezone(tz)
        at = received
        if (m := DELIVERED_AT.search(text)) and (hm := _clock(m[1], m[2], m[3])):
            hour, minute = (int(x) for x in hm.split(":"))
            stated = received.replace(hour=hour, minute=minute, second=0, microsecond=0)
            at = stated if stated <= received else received
        return FoodOrder(SAFEWAY, "delivered", SAFEWAY, day=at.date(), order_number=number[1],
                         delivered_at=at)  # fmt: skip
    when = safeway_when(text)
    if when is None:
        return None
    day, start, end = when
    return FoodOrder(SAFEWAY, status, SAFEWAY, start, end, day, number[1])


def from_email(row: dict[str, Any], tz: ZoneInfo | None = None) -> FoodOrder | None:
    """The food order an email is about by an exact rule (DoorDash's drop-off and
    confirmation; FD5: Safeway's four emails), or None. `tz` is the family's, for the time
    Safeway's delivered email states."""
    name = service(row.get("from_address") or "")
    if name == SAFEWAY:
        return _safeway(row, tz or ZoneInfo("UTC"))
    if name != "DoorDash":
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
