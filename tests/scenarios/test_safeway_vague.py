"""SG7: a vague item ("cereal") isn't guessed. With history, its own message asks which to
add, a button for each common product; a tap adds that one through a one-item job. With no
history it's searched like anything new (SG10)."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx

from tests.fakes.gmail_api import FakeGmail
from tests.fakes.safeway_helper import FakeSafewayHelper
from tests.scenarios.harness import Scenario
from tests.scenarios.test_safeway import ask_for_cart, card, connect, on_the_list
from tests.scenarios.test_safeway_learning import FULL, model, safeway_email
from tests.scenarios.test_triage import inbox
from themi import clock
from themi_home import keys

__all__ = ["inbox"]  # the fixture

REESES = "Reeses Puffs Cereal - 29 Oz"


async def dec_8(scenario: Scenario, inbox: FakeGmail) -> None:
    """The Pi's Dec 8 order, delivered: three cereals in one order."""
    model(scenario)
    clock.freeze(datetime(2026, 12, 9, 3, 12, tzinfo=UTC))
    await safeway_email(scenario, inbox, "Your order has been delivered!", FULL)


def job_items(scenario: Scenario) -> list[list[dict]]:
    return [json.loads(r["items"]) for r in scenario.app.db.query("SELECT items FROM safeway_jobs")]


async def test_the_dec_8_cereals_make_cereal_vague(scenario: Scenario, inbox: FakeGmail) -> None:
    await dec_8(scenario, inbox)
    orders = scenario.app.services.get(keys.safeway_orders)
    offered = orders.vague("cereal")
    assert offered is not None
    assert sorted((k.product_name, qty) for k, qty in offered) == [
        ("Cinnamon Toast Crunch Cereal - 32 Oz", 1),
        ("Malt-O-Meal Cocoa Dyno-Bites Cereal Bag - 32 Oz", 1),
        (REESES, 2),
    ]
    assert orders.vague("soy milk") is None  # one product
    assert orders.vague("extra firm tofu") is None  # the substitute counts for nothing
    orders.say("cereal", REESES)
    assert orders.vague("cereal") is None  # "Always this one" settles it


async def test_the_question_its_buttons_and_a_tap(
    scenario: Scenario, site: httpx.AsyncClient, inbox: FakeGmail
) -> None:
    await dec_8(scenario, inbox)
    helper = FakeSafewayHelper(site, await connect(scenario, site))
    on_the_list(scenario, "bananas", "cereal")
    await ask_for_cart(scenario)
    await scenario.tap("Erin", "Go ahead")
    assert "fill the cart with 1 thing" in card(scenario)
    assert "I'll ask which cereal to add." in card(scenario)
    assert scenario.inbox("Erin")[-1] == "Which cereal should I add?"
    buttons = scenario.last_buttons("Erin")
    assert sorted(buttons[:-1]) == [
        "Cinnamon Toast Crunch Cereal",
        "Malt-O-Meal Cocoa Dyno-Bites Cereal Bag",
        "Reeses Puffs Cereal (2)",
    ]
    assert buttons[-1] == "Done"
    assert (await helper.claim()).status_code == 200
    assert [i["name"] for i in helper.jobs[-1]["items"]] == ["bananas"]  # no cereal yet

    await scenario.tap("Erin", "Reeses Puffs Cereal (2)")
    assert scenario.edits("Erin")[-1]["text"] == (
        "Which cereal should I add?\nAdding Reeses Puffs Cereal (2). Tap another, or Done."
    )
    assert job_items(scenario)[-1] == [
        {"name": "cereal", "qty": 2, "chosen": REESES, "id": None, "size": "29 Oz"}
    ]
    await scenario.tap("Erin", "Reeses Puffs Cereal (2)")
    assert len(job_items(scenario)) == 2  # tapped twice: added once

    # The helper finds it by its exact name: no model call, and no message once it's in.
    await helper.answer(
        helper.jobs[-1]["id"],
        {"items": [{"name": "bananas", "status": "added", "qty": 1,
                    "product": {"id": "970000000", "name": "Bananas - 1 Each", "size": ""}}],
         "stopped": False},
    )  # fmt: skip
    assert (await helper.claim()).status_code == 200
    cereal_job = helper.jobs[-1]
    assert cereal_job["items"] == [
        {"name": "cereal", "qty": 2, "search": "Reeses Puffs Cereal", "product": None}
    ]
    structured = len([r for r in scenario.primary.requests if r.op == "structured"])
    found = {"id": "960000009", "name": REESES, "size": "29 Oz", "price": 5.99, "inStock": True}
    other = {**found, "id": "960000010", "name": "Reeses Puffs Cereal - 11.5 Oz"}
    response = await helper.candidates(
        cereal_job["id"], {"items": [{"name": "cereal", "results": [other, found]}]}
    )
    assert response.json() == {"picks": [{"name": "cereal", "id": "960000009"}]}
    assert len([r for r in scenario.primary.requests if r.op == "structured"]) == structured
    before = len(scenario.inbox("Erin"))
    product = {k: found[k] for k in ("id", "name", "size")}
    await helper.answer(
        cereal_job["id"],
        {"items": [{"name": "cereal", "status": "added", "qty": 2, "product": product}],
         "stopped": False},
    )  # fmt: skip
    assert len(scenario.inbox("Erin")) == before

    await scenario.tap("Erin", "Done")
    assert scenario.edits("Erin")[-1]["text"] == "Which cereal should I add?\nDone."


async def test_an_aisle_word_with_no_history_is_searched_like_anything_new(
    scenario: Scenario, site: httpx.AsyncClient, inbox: FakeGmail
) -> None:
    """SG10 (Michael, 2026-12-23): never bought isn't vague. It's searched, and Themi picks."""
    await dec_8(scenario, inbox)  # "Cookies, Snacks & Candy" is an aisle; no "snacks" bought
    helper = FakeSafewayHelper(site, await connect(scenario, site))
    on_the_list(scenario, "snacks")
    await ask_for_cart(scenario)
    await scenario.tap("Erin", "Go ahead")
    assert "fill the cart with 1 thing" in card(scenario)
    assert (await helper.claim()).status_code == 200
    [item] = helper.jobs[-1]["items"]
    assert (item["name"], item["product"]) == ("snacks", None)
    mix = {"id": "960000011", "name": "Chex Mix Snacks - 8 Oz", "size": "8 Oz", "inStock": True}
    scenario.primary.structured_with = None
    scenario.primary.queue_structured({"picks": [{"item": 1, "result": 1}]})
    response = await helper.candidates(
        helper.jobs[-1]["id"], {"items": [{"name": "snacks", "results": [mix]}]}
    )
    assert response.json() == {"picks": [{"name": "snacks", "id": "960000011"}]}
