"""SG2: a Safeway product maps to one family item, by the model once per new product name
(with the family's own names to reuse), and item names compare evened out."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tests.fakes.modules import bare_services
from tests.fixtures.family import SeededFamily
from themi import clock
from themi.ai.errors import AIError
from themi.storage.migrations import apply_track
from themi_google.triage import Verdict
from themi_home.safeway import SafewayModule
from themi_home.safeway_orders import SafewayOrders, item_key

FIXTURES = Path(__file__).parents[1] / "fixtures" / "food_emails"
FULL = (FIXTURES / "safeway_receipt_full.txt").read_text()
PLACED = (FIXTURES / "safeway_placed.txt").read_text()


class Namer:
    """The model, scripted: names a product by its first words, and records each call."""

    def __init__(self, names: dict[str, str] | None = None, fail: bool = False) -> None:
        self.names = names or {}
        self.fail = fail
        self.calls: list[tuple[list[str], list[str]]] = []

    async def __call__(
        self, member_id: int, products: list[str], family: list[str]
    ) -> dict[str, str]:
        self.calls.append((products, family))
        if self.fail:
            raise AIError("out")
        return {p: self.names.get(p, " ".join(p.split()[:3]).lower()) for p in products}


@pytest.fixture
def namer() -> Namer:
    return Namer({"Planet Oat Unsweetened Original Oatmilk - 52 Oz": "oat milk"})


@pytest.fixture
def orders(family: SeededFamily, namer: Namer) -> SafewayOrders:
    clock.freeze(datetime(2026, 12, 9, 4, 0, tzinfo=UTC))
    assert SafewayModule.migrations is not None
    apply_track(family.db, "safeway", SafewayModule.migrations)
    return SafewayOrders(bare_services(family.store), namer)


def email(email_id: int, subject: str, body: str, number: str = "100000003") -> dict[str, Any]:
    return {"id": email_id, "from_address": "safeway@p.safeway.com", "subject": subject,
            "body_text": body.replace("100000001", number),
            "received_at": "2026-12-09T03:12:49+00:00", "initial": 0}  # fmt: skip


async def hear(orders: SafewayOrders, family: SeededFamily, row: dict[str, Any]) -> None:
    verdict = Verdict(row["id"], "receipt", None, False, "", "")
    await orders.on_verdict(family.erin, None, row, verdict)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("all purpose flour", "all-purpose flour"),
        ("14 oz can of tomatoes", "can of tomatoes"),
        ("oz can of tomatoes", "14 oz can of tomatoes"),
        ("1 gallon storage bags", "gallon storage bags"),
        ("chocolate chips", "Chocolate Chip"),
        ("2 oat milk", "oat milk"),
    ],
)
def test_names_that_are_one_item(a: str, b: str) -> None:
    assert item_key(a) == item_key(b)


def test_names_that_stay_apart() -> None:
    assert item_key("hummus") == "hummus"
    assert item_key("gallon storage bags") != item_key("quart storage bags")
    assert item_key("soy milk") != item_key("oat milk")


async def test_an_orders_new_products_are_named_in_one_call_with_the_familys_names(
    orders: SafewayOrders, family: SeededFamily, namer: Namer
) -> None:
    await hear(orders, family, email(1, "Your order has been delivered!", FULL))
    assert len(namer.calls) == 1
    products, _ = namer.calls[0]
    assert len(products) == 24  # each product once: the missing ravioli is a bought one too
    order = orders.order("100000003")
    assert order is not None
    assert all(line.item_name for line in orders.lines(order))
    assert orders.item_for("Planet Oat Unsweetened Original Oatmilk - 52 Oz") == "oat milk"
    assert orders.db.scalar("SELECT matched_at FROM safeway_orders") is not None


async def test_a_known_product_needs_no_model_call(
    orders: SafewayOrders, family: SeededFamily, namer: Namer
) -> None:
    await hear(orders, family, email(1, "Your order has been delivered!", FULL))
    placed = email(2, "Your delivery order has been placed.", PLACED, "100000200")
    await hear(orders, family, placed)
    assert len(namer.calls) == 2
    assert namer.calls[1][0] == ["Signature SELECT Diced Petite Tomatoes - 14.5 Oz"]  # tofu known


async def test_the_list_and_pantry_names_are_offered_to_reuse(
    orders: SafewayOrders, family: SeededFamily, namer: Namer
) -> None:
    orders.map_product("Some Brand Bagels - 6 Ct", "bagels")
    await hear(orders, family, email(1, "Your delivery order has been placed.", PLACED))
    assert "bagels" in namer.calls[0][1]


async def test_when_the_model_is_out_the_order_waits_for_the_catch_up(
    family: SeededFamily,
) -> None:
    clock.freeze(datetime(2026, 12, 9, 4, 0, tzinfo=UTC))
    assert SafewayModule.migrations is not None
    apply_track(family.db, "safeway", SafewayModule.migrations)
    namer = Namer(fail=True)
    orders = SafewayOrders(bare_services(family.store), namer)
    await hear(orders, family, email(1, "Your delivery order has been placed.", PLACED))
    order = orders.order("100000003")
    assert order is not None
    assert [line.item_name for line in orders.lines(order)] == [None, None]
    namer.fail = False
    await orders.catch_up()
    assert all(line.item_name for line in orders.lines(order))


async def test_a_name_the_model_gets_wrong_is_tried_once(
    family: SeededFamily,
) -> None:
    clock.freeze(datetime(2026, 12, 9, 4, 0, tzinfo=UTC))
    assert SafewayModule.migrations is not None
    apply_track(family.db, "safeway", SafewayModule.migrations)
    namer = Namer({"O Organics Tofu Extra Firm - 14 Oz": "x" * 80})  # too long for an item
    orders = SafewayOrders(bare_services(family.store), namer)
    await hear(orders, family, email(1, "Your delivery order has been placed.", PLACED))
    await orders.catch_up()
    assert len(namer.calls) == 1


async def test_merge_moves_every_product_to_the_kept_name(
    orders: SafewayOrders, family: SeededFamily
) -> None:
    orders.map_product("Signature SELECT Diced Petite Tomatoes - 14.5 Oz", "oz can of tomatoes")
    orders.map_product("Hunts Diced Tomatoes - 14.5 Oz", "14 oz can of tomatoes")
    assert orders.merge("oz can of tomatoes", "can of tomatoes") == 2
    assert orders.items() == [
        ("can of tomatoes",
         ["Hunts Diced Tomatoes - 14.5 Oz", "Signature SELECT Diced Petite Tomatoes - 14.5 Oz"]),
    ]  # fmt: skip
    assert orders.merge("nothing like it", "x") == 0
