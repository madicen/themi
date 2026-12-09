"""SG9: what Safeway's Buy it again page lists, as the page loaded it, is bought evidence
with product ids, dated by the narrowest window it was seen in, with its shelf."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from tests.fakes.safeway_helper import FakeSafewayHelper
from tests.scenarios.harness import Scenario
from tests.scenarios.test_safeway import connect, safeway
from tests.scenarios.test_safeway_learning import model
from themi import clock
from themi.core import keys
from themi_home.safeway_orders import Known

SILK = "Silk Dairy Free Vegan Organic Plain Unsweetened Soy Milk Half Gallon - 64 Fl. Oz."
NOW = datetime(2026, 12, 9, 18, 0, tzinfo=UTC)


def product(pid: str, name: str, **names: str) -> dict[str, Any]:
    return {"id": pid, "name": name, **names}


async def post(
    helper: FakeSafewayHelper, products: list[dict[str, Any]], window: str | None = "13m"
) -> httpx.Response:
    return await helper.client.post(
        "/api/safeway/purchases",
        headers=helper.headers,
        json={"window": window, "products": products},
    )


def known(scenario: Scenario, item: str) -> dict[str, Known]:
    orders = scenario.app.services.get(keys.safeway_orders)
    return {k.product_name: k for k in orders.known(item)}


async def helper_for(scenario: Scenario, site: httpx.AsyncClient) -> FakeSafewayHelper:
    model(scenario)
    clock.freeze(NOW)
    return FakeSafewayHelper(site, await connect(scenario, site))


async def test_buy_it_again_is_bought_evidence_with_ids_and_shelves(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    helper = await helper_for(scenario, site)
    response = await post(
        helper,
        [
            product(
                "960555000",
                SILK,
                department="Dairy, Eggs & Cheese",
                aisle="Milk|1_7_2",
                shelf="Soy Milk",
            ),
            product(
                "960555001",
                "Reeses Puffs Cereal - 29 Oz",
                department="Breakfast & Cereal",
                aisle="Cereal|1_9_1",
            ),
        ],
        window="1m",
    )
    assert response.json() == {"ok": True, "read": 2}
    silk = known(scenario, "soy milk")[SILK]
    assert (silk.product_id, silk.evidence, silk.times_bought, silk.bought_lately) == (
        "960555000", "bought", 1, 1
    )  # fmt: skip
    assert silk.last_bought == NOW - timedelta(days=15.5)
    # The cart adds it by id from now on.
    assert safeway(scenario).for_helper_item("soy milk", 1)["product"]["id"] == "960555000"
    orders = scenario.app.services.get(keys.safeway_orders)
    assert {"soy milk", "cereal", "breakfast", "dairy", "egg", "cheese"} <= orders.aisle_words()
    row = scenario.app.db.one(
        "SELECT aisle, shelf FROM safeway_item_products WHERE product_name = ?",
        ("Reeses Puffs Cereal - 29 Oz",),
    )
    assert row == {"aisle": "Breakfast & Cereal", "shelf": "Cereal"}


async def test_the_narrowest_window_dates_it(scenario: Scenario, site: httpx.AsyncClient) -> None:
    helper = await helper_for(scenario, site)
    silk = [product("960555000", SILK)]
    await post(helper, silk, window="13m")
    assert known(scenario, "soy milk")[SILK].bought_lately == 0  # 198 days ago, as far as we know
    await post(helper, silk, window="3m")
    await post(helper, silk, window="6m")  # wider: changes nothing
    assert known(scenario, "soy milk")[SILK].last_bought == NOW - timedelta(days=46)
    await post(helper, silk, window=None)  # couldn't tell: 13 months
    assert known(scenario, "soy milk")[SILK].last_bought == NOW - timedelta(days=46)
    await scenario.advance(hours=24 * 10)
    await post(helper, silk, window="3m")  # the same window seen later: later
    assert known(scenario, "soy milk")[SILK].last_bought == NOW + timedelta(days=10 - 46)


async def test_one_the_model_cant_name_waits(scenario: Scenario, site: httpx.AsyncClient) -> None:
    clock.freeze(NOW)
    helper = FakeSafewayHelper(site, await connect(scenario, site))
    scenario.primary.fail(1, status=400, op="structured")
    scenario.fallback.fail(1, status=400, op="structured")
    response = await post(helper, [product("960555000", SILK)])
    assert response.json() == {"ok": True, "read": 0}
    assert scenario.app.db.query("SELECT 1 FROM safeway_item_products") == []


async def test_purchases_are_checked(scenario: Scenario, site: httpx.AsyncClient) -> None:
    helper = await helper_for(scenario, site)
    silk = product("960555000", SILK)
    for products, window in (
        ([{**silk, "id": "x1"}], "1m"),
        ([{**silk, "name": ""}], "1m"),
        ([{**silk, "name": "x" * 201}], "1m"),
        ([{**silk, "shelf": "x" * 81}], "1m"),
        ([silk], "2m"),
        ([product(str(960000000 + n), f"Product {n}") for n in range(201)], "1m"),
    ):
        assert (await post(helper, products, window)).status_code == 422
    assert (await post(FakeSafewayHelper(site, "swh_wrong"), [silk])).status_code == 401
    assert scenario.app.db.query("SELECT 1 FROM safeway_item_products") == []
