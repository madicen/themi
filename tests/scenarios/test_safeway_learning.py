"""SG3: a Safeway order from its emails to the grocery list. Placing it changes nothing on
the list (an item may not come) but keeps its items out of another cart; delivery ticks off
what came, once, and says what Safeway was out of. The Pi's real Dec 8 order (anonymised),
delivered at 7:12 pm in Los Angeles."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tests.fakes.gmail_api import FakeGmail
from tests.scenarios.harness import Scenario
from tests.scenarios.test_triage import arrive, inbox, verdict
from themi import clock
from themi.core import keys
from themi_home.pantry import RECEIPT_SYSTEM
from themi_home.safeway_orders import ITEM_SYSTEM

__all__ = ["inbox"]  # the fixture

FIXTURES = Path(__file__).parents[1] / "fixtures" / "food_emails"
SENDER = "Safeway <safeway@p.safeway.com>"
FULL = (FIXTURES / "safeway_receipt_full.txt").read_text()
PLACED = (FIXTURES / "safeway_placed.txt").read_text().replace("100000001", "100000003")
NAMES = {
    "O Organics Tofu Extra Firm - 14 Oz": "extra firm tofu",
    "Azumaya Tofu Extra Firm - 14 Oz": "extra firm tofu",
    "Silk Dairy Free Vegan Organic Plain Unsweetened Soy Milk Half Gallon - 64 Fl. Oz.": "soy milk",
    "O Organics Snack Pack Carrots - 9 Oz": "baby carrot snack packs",
    "Amy's Vegan Spinach Ravioli Bowl - 9 Oz": "vegan spinach ravioli bowls",
    "Reeses Puffs Cereal - 29 Oz": "cereal",
    "Cinnamon Toast Crunch Cereal - 32 Oz": "cereal",
    "Malt-O-Meal Cocoa Dyno-Bites Cereal Bag - 32 Oz": "cereal",
}


def model(scenario: Scenario) -> None:
    """The background calls, answered: the item names for new products (from the prompt's
    numbered list), and the pantry's receipt read (now only for the expense)."""
    provider = scenario.primary

    def answer(system: str) -> dict[str, Any] | None:
        if system == RECEIPT_SYSTEM:
            return {"kind": "grocery", "vendor": "Safeway", "total_cents": 30256, "items": []}
        if system == ITEM_SYSTEM:
            prompt = provider.requests[-1].prompt or ""
            items = []
            for line in prompt.splitlines():
                number, dot, product = line.partition(". ")
                if dot and number.isdigit():
                    name = NAMES.get(product, " ".join(product.split()[:2]).lower())
                    items.append({"number": int(number), "name": name})
            return {"items": items}
        return None

    provider.structured_with = answer


async def safeway_email(s: Scenario, inbox: FakeGmail, subject: str, body: str) -> int:
    [email] = await arrive(s, inbox, {"sender": SENDER, "subject": subject, "text": body})
    s.primary.queue_structured({"results": [{**verdict(email, "receipt", "Safeway order"),
                                            "parcels": []}]})  # fmt: skip
    await s.run_periodic("email.triage")
    return email


def needed(s: Scenario) -> list[str]:
    assert s.app.services.maybe(keys.groceries) is not None
    return sorted(g.name for g in s.app.services.get(keys.groceries).needed())


def purchases(s: Scenario) -> list[tuple[str, str]]:
    return [
        (r["name"], r["quantity"])
        for r in s.app.db.query(
            "SELECT i.name, p.quantity FROM purchases p JOIN pantry_items i ON i.id = p.item_id "
            "WHERE p.vendor = 'Safeway' ORDER BY i.name, p.quantity"
        )
    ]


async def test_delivery_ticks_off_what_came_once_and_says_what_didnt(
    scenario: Scenario, inbox: FakeGmail
) -> None:
    model(scenario)
    clock.freeze(datetime(2026, 12, 8, 23, 0, tzinfo=UTC))  # 3 pm in Los Angeles
    scenario.app.services.get(keys.groceries).add(
        ["extra firm tofu", "soy milk", "cereal", "baby carrot snack packs",
         "vegan spinach ravioli bowls", "bananas"],
        by=scenario.member("Erin"),
    )  # fmt: skip
    before = len(scenario.inbox("Erin"))

    await safeway_email(scenario, inbox, "Your delivery order has been placed.", PLACED)
    assert "extra firm tofu" in needed(scenario)  # placing changes nothing on the list
    cart = scenario.app.services.get(keys.safeway)
    assert "extra firm tofu" not in [i["name"] for i in cart.list_items()]  # but not in a cart
    assert "soy milk" in [i["name"] for i in cart.list_items()]

    clock.freeze(datetime(2026, 12, 9, 3, 12, tzinfo=UTC))
    await safeway_email(scenario, inbox, "Your order has been delivered!", FULL)
    assert needed(scenario) == ["bananas", "vegan spinach ravioli bowls"]
    said = scenario.inbox("Erin")[before:]
    assert said == ["Safeway was out of vegan spinach ravioli bowls, so it's still on the list."]
    bought = purchases(scenario)
    assert ("soy milk", "6x") in bought
    assert bought.count(("cereal", "2x")) == 1  # Reese's Puffs, once
    assert len(bought) == 24  # one purchase per line, whatever the emails before

    # The same order's email again (the picked one, read late): nothing twice.
    await safeway_email(scenario, inbox, "Your receipt", FULL)
    assert len(purchases(scenario)) == 24
    assert scenario.inbox("Erin")[before:] == said


async def test_with_no_delivered_email_the_picked_one_stands_a_day_later(
    scenario: Scenario, inbox: FakeGmail
) -> None:
    model(scenario)
    clock.freeze(datetime(2026, 12, 9, 2, 0, tzinfo=UTC))
    scenario.app.services.get(keys.groceries).add(["soy milk"], by=scenario.member("Erin"))
    await safeway_email(scenario, inbox, "Your receipt", FULL)
    await scenario.run_periodic("safeway.orders")
    assert needed(scenario) == ["soy milk"]  # waiting for the delivered email
    await scenario.advance(hours=25)
    await scenario.run_periodic("safeway.orders")
    assert needed(scenario) == []
