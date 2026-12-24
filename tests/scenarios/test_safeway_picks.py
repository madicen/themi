"""SG6: an item with no product is searched by the helper, and Themi picks from the results
before anything goes in the cart: a word check first, then one model call with the
family's Safeway brands. A pick is named once in the message."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx

from tests.fakes.gmail_api import FakeGmail
from tests.fakes.safeway_helper import FakeSafewayHelper
from tests.scenarios.harness import Scenario
from tests.scenarios.test_safeway import ask_for_cart, connect, on_the_list, safeway
from tests.scenarios.test_safeway_learning import FULL, model, safeway_email
from tests.scenarios.test_triage import inbox
from themi import clock
from themi_home import keys
from themi_home.safeway_picks import PICK_SYSTEM

__all__ = ["inbox"]  # the fixture

GROUND_BEEF = {"id": "960000001", "name": "Signature Farms Ground Beef 80% Lean - 16 Oz",
               "size": "16 Oz", "price": 6.99, "inStock": True, "aisle": "Meat"}  # fmt: skip
PROTEIN_BAR = {"id": "960000002", "name": "ONE Protein Bar Peanut Butter Pie - 2.12 Oz",
               "size": "2.12 Oz", "price": 2.5, "inStock": True, "aisle": "Snacks"}  # fmt: skip
SILK_ORIGINAL = {"id": "960000003", "name": "Silk Original Soymilk - 64 Fl. Oz.",
                 "size": "64 Fl. Oz.", "price": 4.49, "inStock": True}  # fmt: skip
SILK_UNSWEETENED = {"id": "960000004", "name": "Silk Unsweetened Organic Soymilk - 64 Fl. Oz.",
                    "size": "64 Fl. Oz.", "price": 4.99, "inStock": True}  # fmt: skip


async def claimed(scenario: Scenario, site: httpx.AsyncClient, *items: str) -> FakeSafewayHelper:
    """A connected helper holding a job for `items`, none with a product."""
    helper = FakeSafewayHelper(site, await connect(scenario, site))
    on_the_list(scenario, *items)
    await ask_for_cart(scenario)
    await scenario.tap("Erin", "Go ahead")
    assert (await helper.claim()).status_code == 200
    assert all(i["product"] is None for i in helper.jobs[-1]["items"])
    return helper


def structured_calls(scenario: Scenario) -> list[Any]:
    return [r for r in scenario.primary.requests if r.op == "structured"]


async def test_the_word_check_drops_ground_beef_without_a_model_call(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    helper = await claimed(scenario, site, "pound plus bar")
    job = helper.jobs[-1]["id"]
    before = len(structured_calls(scenario))
    response = await helper.candidates(
        job, {"items": [{"name": "pound plus bar", "results": [GROUND_BEEF]}]}
    )
    assert response.status_code == 200
    assert response.json() == {"picks": [{"name": "pound plus bar", "id": None}]}
    assert len(structured_calls(scenario)) == before


async def test_the_models_pick_and_none_and_the_new_line(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    helper = await claimed(scenario, site, "soy milk", "pound plus bar")
    job = helper.jobs[-1]["id"]
    scenario.primary.queue_structured(
        {"picks": [{"item": 1, "result": 1}, {"item": 2, "result": 0}]}
    )
    response = await helper.candidates(
        job,
        {
            "items": [
                {"name": "soy milk", "results": [SILK_ORIGINAL, SILK_UNSWEETENED, GROUND_BEEF]},
                {"name": "pound plus bar", "results": [GROUND_BEEF, PROTEIN_BAR]},
            ]
        },
    )
    assert response.json() == {
        "picks": [{"name": "soy milk", "id": "960000003"}, {"name": "pound plus bar", "id": None}]
    }
    [call] = structured_calls(scenario)[-1:]
    assert call.system == PICK_SYSTEM
    data = call.prompt.split('<data source="Safeway search results">')[1]
    assert "Item 1: soy milk\n  1. Silk Original Soymilk - 64 Fl. Oz." in data
    assert "Ground Beef" not in data.split("Item 2")[0]  # the word check came first
    assert "Item 2: pound plus bar\n  1. ONE Protein Bar" in data

    added = {"id": "960000003", "name": "Silk Original Soymilk - 64 Fl. Oz.", "size": "64 Fl. Oz."}
    await helper.answer(
        job,
        {
            "items": [
                {"name": "soy milk", "status": "added", "qty": 1, "product": added},
                {"name": "pound plus bar", "status": "not_found", "qty": 1, "product": None},
            ],
            "stopped": False,
        },
    )
    assert scenario.inbox("Erin")[-1] == (
        "1 thing in the Safeway cart. New: I picked Silk Original Soymilk for soy milk. I "
        "couldn't find pound plus bar at Safeway. Where's it from? Ready when you are."
    )
    # A guess now, so the next cart adds it by id.
    assert safeway(scenario).for_helper_item("soy milk", 1)["product"]["id"] == "960000003"


async def test_a_model_that_cant_answer_picks_nothing(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    helper = await claimed(scenario, site, "soy milk")
    scenario.primary.fail(1, status=400, op="structured")
    scenario.fallback.fail(1, status=400, op="structured")
    response = await helper.candidates(
        helper.jobs[-1]["id"], {"items": [{"name": "soy milk", "results": [SILK_ORIGINAL]}]}
    )
    assert response.json() == {"picks": [{"name": "soy milk", "id": None, "why": "no-answer"}]}


async def test_candidates_are_checked(scenario: Scenario, site: httpx.AsyncClient) -> None:
    helper = await claimed(scenario, site, "soy milk")
    job = helper.jobs[-1]["id"]

    async def status(body: Any, job_id: int = job) -> int:
        return (await helper.candidates(job_id, body)).status_code

    assert await status({"items": [{"name": "eggs", "results": []}]}) == 422  # not in the job
    assert await status({"items": [{"name": "soy milk", "results": [SILK_ORIGINAL] * 11}]}) == 422
    bad_id = {**SILK_ORIGINAL, "id": "../cart"}
    assert await status({"items": [{"name": "soy milk", "results": [bad_id]}]}) == 422
    stock = {**SILK_ORIGINAL, "inStock": "yes"}
    assert await status({"items": [{"name": "soy milk", "results": [stock]}]}) == 422
    twice = {"name": "soy milk", "results": []}
    assert await status({"items": [twice, twice]}) == 422
    assert await status({"items": "soy milk"}) == 422
    assert await status({"items": []}, job_id=job + 1) == 422  # not this helper's job
    other = FakeSafewayHelper(site, await connect(scenario, site, "Husband"))
    assert (await other.candidates(job, {"items": []})).status_code == 422
    assert (await FakeSafewayHelper(site, "swh_wrong").candidates(job, {})).status_code == 401


async def test_the_popups_own_fill_asks_the_same_way(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    helper = FakeSafewayHelper(site, await connect(scenario, site))
    scenario.primary.queue_structured({"picks": [{"item": 1, "result": 2}]})
    response = await helper.pick(
        {"items": [{"name": "soy milk", "results": [SILK_ORIGINAL, SILK_UNSWEETENED]}]}
    )
    assert response.json() == {"picks": [{"name": "soy milk", "id": "960000004"}]}
    item = safeway(scenario).for_helper_item("soy milk", 1)
    assert item["product"]["id"] == "960000004"  # a guess, used next time
    orders = scenario.app.services.get(keys.safeway_orders)
    [known] = orders.known("soy milk")
    assert known.evidence == "guessed"


async def test_a_like_items_bought_brand_goes_first_in_the_search(
    scenario: Scenario, inbox: FakeGmail
) -> None:
    model(scenario)
    clock.freeze(datetime(2026, 12, 9, 3, 12, tzinfo=UTC))
    await safeway_email(scenario, inbox, "Your order has been delivered!", FULL)
    item = safeway(scenario).for_helper_item("silken tofu", 1)
    assert item == {"name": "silken tofu", "qty": 1, "search": "O Organics silken tofu",
                    "product": None}  # fmt: skip
    plain = safeway(scenario).for_helper_item("qzxjvwk", 1)
    assert plain["search"] == "qzxjvwk"


# ----- SG10: Dec 23's fill -----------------------------------------------------------------


async def test_a_brand_comes_only_from_the_same_kind_of_thing(
    scenario: Scenario, inbox: FakeGmail
) -> None:
    orders = scenario.app.services.get(keys.safeway_orders)
    for product, item in [
        ("CLIF BAR Crunchy Peanut Butter Energy Protein Bars - 10 Count",
         "crunchy peanut butter energy protein bars"),
        ("CLIF BAR Chocolate Brownie Energy Protein Bars - 10 Count", "chocolate brownie bars"),
        ("Violife Just Like Cream Cheese - 7 Oz", "vegan cream cheese"),
    ]:  # fmt: skip
        orders.map_product(product, item)
        orders._set(product, "history_days = 31, history_seen_at = ?", clock.now().isoformat())
    cart = safeway(scenario)
    assert cart.for_helper_item("butter", 1)["search"] == "butter"  # not "CLIF BAR butter"
    assert cart.for_helper_item("cream cheese", 1)["search"] == "Violife cream cheese"


async def test_a_remembered_product_with_nothing_in_common_isnt_added(scenario: Scenario) -> None:
    cart = safeway(scenario)
    cart.remember("pound plus bar", GROUND_BEEF)
    cart.remember("soy milk", SILK_ORIGINAL)
    assert cart.for_helper_item("pound plus bar", 1)["product"] is None
    assert cart.for_helper_item("soy milk", 1)["product"]["id"] == "960000003"


async def test_the_popups_aisle_word_with_no_history_is_picked(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    orders = scenario.app.services.get(keys.safeway_orders)
    orders.map_product("Some Wraps - 6 Oz", "wraps", aisle="Tortillas & Wraps")
    helper = FakeSafewayHelper(site, await connect(scenario, site))
    shell = {"id": "960000009", "name": "Mission Tortillas - 20 Oz", "size": "20 Oz"}
    scenario.primary.queue_structured({"picks": [{"item": 1, "result": 1}]})
    response = await helper.pick({"items": [{"name": "tortillas", "results": [shell]}]})
    assert response.json() == {"picks": [{"name": "tortillas", "id": "960000009"}]}


async def test_the_popups_pick_is_ticked_off_under_the_lists_own_name(
    scenario: Scenario, site: httpx.AsyncClient, inbox: FakeGmail
) -> None:
    """ "plain soy drink" on the list, picked by Themi, came as what the family calls "soy milk"."""
    model(scenario)
    clock.freeze(datetime(2026, 12, 8, 23, 0, tzinfo=UTC))
    silk = "Silk Dairy Free Vegan Organic Plain Unsweetened Soy Milk Half Gallon - 64 Fl. Oz."
    orders = scenario.app.services.get(keys.safeway_orders)
    orders.map_product(silk, "soy milk")
    helper = FakeSafewayHelper(site, await connect(scenario, site))
    on_the_list(scenario, "plain soy drink", "bananas")
    scenario.primary.queue_structured({"picks": [{"item": 1, "result": 1}]})
    result = {"id": "960041542", "name": silk, "size": "64 Fl. Oz.", "inStock": True}
    await helper.pick({"items": [{"name": "plain soy drink", "results": [result]}]})
    clock.freeze(datetime(2026, 12, 9, 3, 12, tzinfo=UTC))
    await safeway_email(scenario, inbox, "Your order has been delivered!", FULL)
    left = [g.name for g in scenario.app.services.get(keys.groceries).needed()]
    assert left == ["bananas"]
