"""SG8: the cart as someone heads to checkout teaches Themi what they changed: a product
taken out is not this one, one put in its place is chosen, a changed quantity is the usual
one, and a line added by hand for a list item is chosen. Nothing is said."""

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
from themi.core import keys
from themi_home.safeway_orders import Known

__all__ = ["inbox"]  # the fixture

OATLY = {"id": "960451820", "name": "Oatly Oatmilk - 64 Oz", "size": "64 Oz", "qty": 1}
JIF = {"id": "960222333", "name": "Jif Creamy Peanut Butter - 16 Oz", "size": "16 Oz", "qty": 1}
SILK = "Silk Dairy Free Vegan Organic Plain Unsweetened Soy Milk Half Gallon - 64 Fl. Oz."


def line(pid: str, name: str, qty: int = 1) -> dict[str, Any]:
    return {"id": pid, "name": name, "size": "1 Each", "qty": qty}


async def filled(scenario: Scenario, site: httpx.AsyncClient) -> FakeSafewayHelper:
    """Eggs, oat milk and bananas filled by the helper: products 970000000 to 970000002."""
    clock.freeze(datetime(2026, 12, 10, 18, 0, tzinfo=UTC))
    helper = FakeSafewayHelper(site, await connect(scenario, site))
    on_the_list(scenario, "eggs", "oat milk", "bananas")
    await ask_for_cart(scenario)
    await scenario.tap("Erin", "Go ahead")
    assert (await helper.fill()).status_code == 200
    return helper


async def snapshot(helper: FakeSafewayHelper, lines: list[dict[str, Any]]) -> httpx.Response:
    return await helper.client.post(
        "/api/safeway/cart-snapshot", headers=helper.headers, json={"lines": lines}
    )


def known(scenario: Scenario, item: str) -> dict[str, Known]:
    orders = scenario.app.services.get(keys.safeway_orders)
    return {k.product_name: k for k in orders.known(item)}


async def test_what_they_changed_at_checkout_is_learned(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    helper = await filled(scenario, site)
    on_the_list(scenario, "peanut butter")  # added after the fill: bought by hand
    before = len(scenario.inbox("Erin"))
    response = await snapshot(
        helper,
        [line("970000000", "Eggs - 1 Each", qty=3), OATLY, JIF],  # no bananas, Oatly for oat milk
    )
    assert response.json() == {"ok": True, "kept": True}

    assert known(scenario, "bananas")["Bananas - 1 Each"].not_this
    oat = known(scenario, "oat milk")
    assert oat["Oat Milk - 1 Each"].not_this
    assert oat["Oatly Oatmilk - 64 Oz"].evidence == "chosen"
    assert known(scenario, "peanut butter")["Jif Creamy Peanut Butter - 16 Oz"].evidence == "chosen"
    eggs = known(scenario, "eggs")["Eggs - 1 Each"]
    assert not eggs.not_this
    assert scenario.app.services.get(keys.safeway_orders).usual_for("eggs") == 3
    assert len(scenario.inbox("Erin")) == before  # nothing is said

    # The next cart: three eggs when the list gives no number, Oatly by id, no old bananas.
    items = {i["name"]: i for i in safeway(scenario).list_items()}
    assert items["eggs"]["qty"] == 3
    assert safeway(scenario).for_helper_item("oat milk", 1)["product"]["id"] == "960451820"
    assert safeway(scenario).for_helper_item("bananas", 1)["product"] is None


async def test_a_number_on_the_list_wins_over_the_usual_quantity(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    helper = await filled(scenario, site)
    await snapshot(helper, [line("970000000", "Eggs - 1 Each", qty=3)])
    groceries = scenario.app.services.get(keys.groceries)
    groceries.finish("eggs")
    on_the_list(scenario, "2 eggs")
    assert {i["name"]: i["qty"] for i in safeway(scenario).list_items()}["eggs"] == 2


async def test_one_snapshot_per_ten_minutes(scenario: Scenario, site: httpx.AsyncClient) -> None:
    helper = await filled(scenario, site)
    assert (await snapshot(helper, [OATLY])).json()["kept"] is True
    await scenario.advance(minutes=9)
    assert (await snapshot(helper, [OATLY])).json()["kept"] is False
    await scenario.advance(minutes=2)
    assert (await snapshot(helper, [OATLY])).json()["kept"] is True


async def test_snapshots_are_checked(scenario: Scenario, site: httpx.AsyncClient) -> None:
    helper = FakeSafewayHelper(site, await connect(scenario, site))
    for bad in (
        [{**OATLY, "id": "../cart"}],
        [{**OATLY, "qty": 0}],
        [{**OATLY, "qty": True}],
        [{**OATLY, "name": ""}],
        [OATLY, OATLY],
        [line(str(960000000 + n), f"Product {n}") for n in range(401)],
    ):
        assert (await snapshot(helper, bad)).status_code == 422
    assert (await helper.client.post(
        "/api/safeway/cart-snapshot", headers=helper.headers, json={"lines": "x"}
    )).status_code == 422  # fmt: skip
    wrong = FakeSafewayHelper(site, "swh_wrong")
    assert (await snapshot(wrong, [OATLY])).status_code == 401
    assert scenario.app.db.query("SELECT 1 FROM safeway_checkouts") == []


async def test_the_delivered_email_takes_the_snapshots_ids_and_it_goes(
    scenario: Scenario, site: httpx.AsyncClient, inbox: FakeGmail
) -> None:
    model(scenario)
    clock.freeze(datetime(2026, 12, 8, 20, 0, tzinfo=UTC))
    helper = FakeSafewayHelper(site, await connect(scenario, site))
    assert (await snapshot(helper, [line("960555000", SILK, qty=6)])).json()["kept"]
    clock.freeze(datetime(2026, 12, 9, 3, 12, tzinfo=UTC))
    await safeway_email(scenario, inbox, "Your order has been delivered!", FULL)
    assert known(scenario, "soy milk")[SILK].product_id == "960555000"
    assert scenario.app.db.query("SELECT 1 FROM safeway_checkouts") == []


async def test_a_snapshot_is_dropped_after_14_days(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    helper = FakeSafewayHelper(site, await connect(scenario, site))
    await snapshot(helper, [OATLY])
    await scenario.advance(hours=24 * 13)
    await scenario.run_periodic("safeway.orders")
    assert len(scenario.app.db.query("SELECT 1 FROM safeway_checkouts")) == 1
    await scenario.advance(hours=24 * 2)
    await scenario.run_periodic("safeway.orders")
    assert scenario.app.db.query("SELECT 1 FROM safeway_checkouts") == []
