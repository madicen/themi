"""SG5: grocery items have a store. One from another store stays out of the Safeway cart,
and the message names it once; an item the helper couldn't find asks where it's from, with
the family's other grocery stores as buttons."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx

from tests.fakes.gmail_api import FakeGmail
from tests.fakes.safeway_helper import FakeSafewayHelper
from tests.scenarios.harness import Scenario
from tests.scenarios.test_safeway import ask_for_cart, connect, on_the_list
from tests.scenarios.test_safeway_learning import FULL, model, safeway_email
from tests.scenarios.test_triage import arrive, inbox, verdict
from themi import clock
from themi.core import keys
from themi_home.buying import ThingsToBuy

__all__ = ["inbox"]  # the fixture

QUESTION = "I couldn't find pound plus bar at Safeway. Where's it from?"


def buying(scenario: Scenario) -> ThingsToBuy:
    assert scenario.app.services.maybe(keys.buying) is not None
    return scenario.app.services.get(keys.buying)


async def trader_joes_receipt(scenario: Scenario, inbox: FakeGmail) -> None:
    """A Trader Joe's grocery receipt: the family buys groceries there, and what it bought
    comes from there."""
    (receipt,) = await arrive(
        scenario,
        inbox,
        {
            "sender": "Trader Joe's <receipts@traderjoes.com>",
            "subject": "Your Trader Joe's receipt",
            "text": "Dark Chocolate Peanut Butter Cups $4.49\nTotal $4.49",
        },
    )
    scenario.primary.queue_structured({"results": [verdict(receipt, "receipt", "TJ's, $4.49")]})
    scenario.primary.queue_structured(
        {
            "kind": "grocery",
            "vendor": "Trader Joe's",
            "items": [{"name": "peanut butter cups", "quantity": "1", "price_cents": 449}],
        }
    )
    await scenario.run_periodic("email.triage")


async def fill(scenario: Scenario, site: httpx.AsyncClient, outcomes: dict[str, str]) -> list:
    """Ask for the cart, say yes, and have the helper fill it; returns its job's items."""
    helper = FakeSafewayHelper(site, await connect(scenario, site))
    await ask_for_cart(scenario)
    await scenario.tap("Erin", "Go ahead")
    response = await helper.fill(outcomes)
    assert response.status_code == 200
    return helper.jobs[-1]["items"]


async def test_a_trader_joes_item_is_left_out_and_named(
    scenario: Scenario, site: httpx.AsyncClient, inbox: FakeGmail
) -> None:
    await trader_joes_receipt(scenario, inbox)
    assert buying(scenario).store_of("peanut butter cups") == "Trader Joe's"
    scenario.primary.queue_tool_call(
        "set_usual_store", {"item": "pound plus bar", "store": "Trader Joe's"}
    )
    scenario.primary.queue_text("Noted.")
    await scenario.say("Erin", "Pound plus bars are from Trader Joe's")
    on_the_list(scenario, "eggs", "pound plus bar", "peanut butter cups")

    items = await fill(scenario, site, {})
    assert [i["name"] for i in items] == ["eggs"]
    assert scenario.inbox("Erin")[-1] == (
        "1 thing in the Safeway cart. Left off: pound plus bar (Trader Joe's) and peanut "
        "butter cups (Trader Joe's). Ready when you are."
    )
    assert "Where's it from?" not in scenario.inbox("Erin")[-1]


async def test_the_questions_buttons_set_the_store(
    scenario: Scenario, site: httpx.AsyncClient, inbox: FakeGmail
) -> None:
    await trader_joes_receipt(scenario, inbox)
    on_the_list(scenario, "eggs", "pound plus bar")

    await fill(scenario, site, {"pound plus bar": "not_found"})
    asked = f"1 thing in the Safeway cart. {QUESTION} Ready when you are."
    assert scenario.inbox("Erin")[-1] == asked
    assert scenario.last_buttons("Erin") == ["Trader Joe's", "Somewhere else", "It's at Safeway"]

    await scenario.tap("Erin", "Trader Joe's")
    assert scenario.edits("Erin")[-1]["text"] == (
        f"{asked}\nNoted: pound plus bar comes from Trader Joe's, so I'll leave it off the "
        "Safeway cart."
    )
    assert buying(scenario).store_of("pound plus bar") == "Trader Joe's"
    assert [i["name"] for i in scenario.app.services.get(keys.safeway).list_items()] == ["eggs"]


async def test_somewhere_else_leaves_it_off_without_a_store_name(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    on_the_list(scenario, "eggs", "pound plus bar")
    await fill(scenario, site, {"pound plus bar": "not_found"})
    assert scenario.last_buttons("Erin") == ["Somewhere else", "It's at Safeway"]  # no others
    await scenario.tap("Erin", "Somewhere else")
    assert "Noted: pound plus bar isn't from Safeway" in scenario.edits("Erin")[-1]["text"]
    assert scenario.app.services.get(keys.safeway).left_off() == [
        ("pound plus bar", "another store")
    ]


async def test_its_at_safeway_keeps_it_in_and_asks_no_more(
    scenario: Scenario, site: httpx.AsyncClient, inbox: FakeGmail
) -> None:
    await trader_joes_receipt(scenario, inbox)
    on_the_list(scenario, "eggs", "pound plus bar")
    await fill(scenario, site, {"pound plus bar": "not_found"})
    await scenario.tap("Erin", "It's at Safeway")
    assert scenario.edits("Erin")[-1]["text"].endswith(
        "Noted: pound plus bar is at Safeway, so it stays in the cart."
    )
    assert buying(scenario).store_of("pound plus bar") == "Safeway"

    # The next cart has it, and not finding it again only says so.
    items = await fill(scenario, site, {"pound plus bar": "not_found"})
    assert [i["name"] for i in items] == ["eggs", "pound plus bar"]
    assert scenario.inbox("Erin")[-1] == (
        "1 thing in the Safeway cart; I couldn't find pound plus bar. Ready when you are."
    )


async def test_a_list_all_from_other_stores_stages_nothing(scenario: Scenario) -> None:
    buying(scenario).remember("pound plus bar", store="Trader Joe's")
    on_the_list(scenario, "pound plus bar")
    await ask_for_cart(scenario)
    assert scenario.app.db.query("SELECT 1 FROM pending_actions") == []
    result = scenario.primary.requests[-1].messages[-1]
    assert "Everything on the grocery list comes from another store (pound plus bar from " \
        "Trader Joe's)" in str(result)  # fmt: skip


async def test_a_safeway_order_sets_a_store_only_where_theres_none(
    scenario: Scenario, inbox: FakeGmail
) -> None:
    model(scenario)
    buying(scenario).remember("cereal", store="Costco")
    clock.freeze(datetime(2026, 12, 9, 3, 12, tzinfo=UTC))
    await safeway_email(scenario, inbox, "Your order has been delivered!", FULL)
    assert buying(scenario).store_of("soy milk") == "Safeway"
    assert buying(scenario).store_of("extra firm tofu") == "Safeway"
    assert buying(scenario).store_of("cereal") == "Costco"  # someone said: it stays
