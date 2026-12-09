"""The cart at checkout (SG8): when someone clicks Checkout on safeway.com's cart page, the
helper reads the cart and sends Themi a snapshot. Nothing is said to the family; what it
teaches shows on the website.

Against the last done job (within 14 days), each product Themi added:
- still there with another quantity: that's the usual quantity for it;
- gone: not this one for its item; with another product for the same item in its place (it
  shares a word with the item, and wasn't one Themi added), that one is chosen.
And a line nobody's job added that matches one item on the grocery list is chosen for it.
Every line stays with the snapshot until the order's delivered email (its lines then give
the email's products their ids), or 14 days.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.localtime import to_utc_iso
from themi_home.safeway_orders import short_name
from themi_home.safeway_picks import words

if TYPE_CHECKING:
    from themi_home.safeway import Helper, SafewayCart

MAX_LINES = 400
MAX_QTY = 99
SNAPSHOT_EVERY = timedelta(minutes=10)
COMPARE_WITHIN = timedelta(days=14)


class InvalidSnapshot(ValueError):
    """What the helper sent as the cart isn't valid; nothing was kept."""


@dataclass(frozen=True)
class CartLine:
    id: str
    name: str
    size: str
    qty: int

    @property
    def product(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "size": self.size}


def check_snapshot(raw: Any) -> list[CartLine]:
    """The cart as the helper read it: at most 400 lines, each a Safeway product id, a
    name, a size and a quantity, each product once."""
    if not isinstance(raw, dict) or not isinstance(raw.get("lines"), list):
        raise InvalidSnapshot("a snapshot needs a list of lines")
    if len(raw["lines"]) > MAX_LINES:
        raise InvalidSnapshot("at most 400 lines")
    lines: dict[str, CartLine] = {}
    for line in raw["lines"]:
        if not isinstance(line, dict):
            raise InvalidSnapshot("each line must be an object")
        pid, name, size, qty = (
            line.get("id"),
            line.get("name"),
            line.get("size", ""),
            line.get("qty"),
        )
        if not isinstance(pid, str) or not re.fullmatch(r"\d{1,20}", pid):
            raise InvalidSnapshot("a product id is Safeway's digits")
        if not isinstance(name, str) or not name.strip() or len(name) > 200:
            raise InvalidSnapshot("a line needs a name of at most 200 characters")
        if not isinstance(size, str) or len(size) > 40:
            raise InvalidSnapshot("a size is at most 40 characters")
        if isinstance(qty, bool) or not isinstance(qty, int) or not 1 <= qty <= MAX_QTY:
            raise InvalidSnapshot("a quantity is 1 to 99")
        if pid in lines:
            raise InvalidSnapshot("a product sent twice")
        lines[pid] = CartLine(pid, " ".join(name.split()), " ".join(size.split()), qty)
    return list(lines.values())


def _shares(item: str, line: CartLine) -> int:
    return len(words(item) & words(short_name(line.name)))


class Checkout:
    def __init__(self, cart: SafewayCart) -> None:
        self.cart = cart
        self.services = cart.services
        self.db = cart.db

    def take(self, helper: Helper, raw: Any) -> bool:
        """A snapshot from the cart page. Returns whether it was kept (one per 10 minutes)."""
        from themi.core import keys

        lines = check_snapshot(raw)
        now = clock.now()
        if self.db.one(
            "SELECT 1 FROM safeway_checkouts WHERE taken_at > ?",
            (to_utc_iso(now - SNAPSHOT_EVERY),),
        ):
            return False
        job = self.db.one(
            "SELECT id, results FROM safeway_jobs WHERE status = 'done' AND results IS NOT NULL "
            "AND finished_at >= ? ORDER BY finished_at DESC, id DESC LIMIT 1",
            (to_utc_iso(now - COMPARE_WITHIN),),
        )
        self.db.execute(
            "INSERT INTO safeway_checkouts (helper_id, job_id, lines, taken_at) "
            "VALUES (?, ?, ?, ?)",
            (helper.id, job["id"] if job else None,
             json.dumps([line.__dict__ for line in lines]), to_utc_iso(now)),
        )  # fmt: skip
        orders = self.services.maybe(keys.safeway_orders)
        if orders is not None:
            self._learn(orders, json.loads(job["results"])["items"] if job else [], lines)
        return True

    def _learn(self, orders: Any, added: list[dict[str, Any]], lines: list[CartLine]) -> None:
        in_cart = {line.id: line for line in lines}
        ours = {
            str(r["product"]["id"]): r
            for r in added
            if r["status"] == "added" and r.get("product") is not None
        }
        used: set[str] = set()
        for pid, result in ours.items():
            item = str(result["name"])
            if pid in in_cart:
                if in_cart[pid].qty != result["qty"]:
                    orders.set_usual_qty(pid, in_cart[pid].qty)
                continue
            orders.turn_down_id(pid)
            instead = sorted(
                (
                    line
                    for line in lines
                    if line.id not in ours and line.id not in used and _shares(item, line)
                ),
                key=lambda line: -_shares(item, line),
            )
            if instead:
                used.add(instead[0].id)
                orders.learn_pick(item, instead[0].product, "chosen")
        listed = self._listed()
        for line in lines:
            if line.id in ours or line.id in used:
                continue
            scores = sorted(((_shares(name, line), name) for name in listed), reverse=True)
            if scores and scores[0][0] and (len(scores) == 1 or scores[1][0] < scores[0][0]):
                orders.learn_pick(scores[0][1], line.product, "chosen")

    def _listed(self) -> list[str]:
        from themi_home.safeway import list_entry

        names = {list_entry(g.name)[0] for g in self.cart.groceries.needed()}
        return sorted(n for n in names if n)
