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


# ----- SG4: the item's history ----------------------------------------------------------

SILK_ORGANIC = "Silk Dairy Free Vegan Organic Plain Unsweetened Soy Milk Half Gallon - 64 Fl. Oz."
SILK_ORIGINAL = "Silk Original Dairy Free Protein Soy Milk Half Gallon - 64 Fl. Oz."


async def test_soy_milk_is_what_the_order_brought_not_the_old_guess(
    family: SeededFamily,
) -> None:
    clock.freeze(datetime(2026, 12, 9, 4, 0, tzinfo=UTC))
    assert SafewayModule.migrations is not None
    apply_track(family.db, "safeway", SafewayModule.migrations)
    orders = SafewayOrders(bare_services(family.store), Namer({SILK_ORGANIC: "soy milk"}))
    orders.learn_pick("soy milk", {"id": "136010786", "name": SILK_ORIGINAL, "size": ""},
                      "guessed")  # fmt: skip
    choice = orders.choice("soy milk")
    assert choice is not None and choice.product_name == SILK_ORIGINAL
    await hear(orders, family, email(1, "Your order has been delivered!", FULL))
    choice = orders.choice("soy milk")
    assert choice is not None and choice.product_name == SILK_ORGANIC
    assert (choice.evidence, choice.times_bought, choice.product_id) == ("bought", 1, None)
    # The helper finds it by name and adds it: now its id is known too.
    orders.learn_pick("soy milk", {"id": "960000001", "name": SILK_ORGANIC, "size": ""},
                      "guessed")  # fmt: skip
    choice = orders.choice("soy milk")
    assert choice is not None and (choice.product_id, choice.evidence) == ("960000001", "bought")


async def test_a_substitute_counts_for_nothing(orders: SafewayOrders, family: SeededFamily) -> None:
    orders.map_product("Azumaya Tofu Extra Firm - 14 Oz", "extra firm tofu")
    orders.map_product("O Organics Tofu Extra Firm - 14 Oz", "extra firm tofu")
    await hear(orders, family, email(1, "Your order has been delivered!", FULL))
    choice = orders.choice("extra firm tofu")
    assert choice is not None and choice.product_name == "O Organics Tofu Extra Firm - 14 Oz"
    azumaya = [k for k in orders.known("extra firm tofu") if k.product_name.startswith("Azumaya")]
    assert azumaya[0].times_bought == 0


async def test_always_and_not_this(orders: SafewayOrders, family: SeededFamily) -> None:
    orders.learn_pick("oat milk", {"id": "1", "name": "Oatly Oatmilk - 64 Oz"}, "guessed")
    orders.learn_pick("oat milk", {"id": "2", "name": "Planet Oat Oatmilk - 52 Oz"}, "chosen")
    choice = orders.choice("oat milk")
    assert choice is not None and choice.product_name == "Planet Oat Oatmilk - 52 Oz"
    assert orders.turn_down("Planet Oat Oatmilk - 52 Oz")
    choice = orders.choice("oat milk")
    assert choice is not None and choice.product_name == "Oatly Oatmilk - 64 Oz"
    assert orders.say("oat milk", "Planet Oat Oatmilk - 52 Oz")
    choice = orders.choice("oat milk")
    assert choice is not None and (choice.product_name, choice.said) == (
        "Planet Oat Oatmilk - 52 Oz", True,
    )  # fmt: skip
    assert not orders.say("oat milk", "Nothing Like It")


# ----- SG10: Dec 23's order, matched to the wrong items ------------------------------------

TORTILLAS = "Signature SELECT Burrito Style Flour Tortillas 8 Count - 19.2 Oz"
KARO_LIGHT = "Karo Corn Syrup Light - 16 Oz"


async def test_a_family_name_with_nothing_in_common_is_asked_again_without_it(
    family: SeededFamily,
) -> None:
    calls: list[list[str]] = []

    async def namer(member_id: int, products: list[str], names: list[str]) -> dict[str, str]:
        calls.append(names)
        return dict.fromkeys(products, "bagel" if "bagel" in names else "tortillas")

    assert SafewayModule.migrations is not None
    apply_track(family.db, "safeway", SafewayModule.migrations)
    orders = SafewayOrders(bare_services(family.store), namer)
    named = await orders.names_for(family.erin.id, [TORTILLAS], ["bagel", "soy milk"])
    assert named == {TORTILLAS: "tortillas"}
    assert calls == [["bagel", "soy milk"], ["soy milk"]]


async def test_an_old_doubtful_match_is_checked_once(
    orders: SafewayOrders, family: SeededFamily, namer: Namer
) -> None:
    await hear(orders, family, email(1, "Your order has been delivered!", FULL))
    orders.map_product(TORTILLAS, "bagel")
    orders.map_product(KARO_LIGHT, "dark corn syrup")
    orders.map_product("Oatly Oatmilk - 64 Oz", "oat milk")
    said = "Karo Corn Syrup Dark - 16 Oz"
    orders.map_product(said, "pancake syrup")
    orders.say("pancake syrup", said)
    orders.db.execute("UPDATE safeway_item_products SET checked_at = NULL")  # from before
    namer.names |= {TORTILLAS: "tortillas", KARO_LIGHT: "light corn syrup"}
    namer.calls.clear()
    await orders.catch_up()
    asked = [p for products, _ in namer.calls for p in products]
    assert TORTILLAS in asked and KARO_LIGHT in asked
    assert "Oatly Oatmilk - 64 Oz" not in asked  # every word of "oat milk" is in it
    assert said not in asked
    assert orders.item_for(TORTILLAS) == "tortillas"
    assert orders.item_for(KARO_LIGHT) == "light corn syrup"
    namer.calls.clear()
    await orders.catch_up()
    assert namer.calls == []


async def test_tortillas_filed_under_bagel_are_what_the_next_cart_adds(
    orders: SafewayOrders,
) -> None:
    orders.map_product("Signature SELECT White Corn Tortillas 30 Count - 25 Oz",
                       "white corn tortillas", aisle="Tortillas & Wraps")  # fmt: skip
    orders.map_product(TORTILLAS, "bagel")
    orders.db.execute(
        "UPDATE safeway_item_products SET product_id = '960223476', history_days = 396, "
        "history_seen_at = '2026-12-09T00:00:00+00:00' WHERE product_name = ?", (TORTILLAS,)
    )  # fmt: skip
    assert orders.choice("tortillas") is None
    orders.move(TORTILLAS, "tortillas")
    choice = orders.choice("tortillas")
    assert choice is not None and choice.product_id == "960223476"
    assert orders.vague("tortillas") is None  # an aisle's name, but one product


async def test_a_product_moves_to_an_item_of_its_own(orders: SafewayOrders) -> None:
    orders.map_product(TORTILLAS, "bagel")
    orders.map_product("Dave's Bagel - 16 Oz", "bagel")
    assert orders.move(TORTILLAS, "tortillas")
    assert orders.item_for(TORTILLAS) == "tortillas"
    assert orders.item_for("Dave's Bagel - 16 Oz") == "bagel"
    assert not orders.move("Never seen - 1 Oz", "tortillas")
