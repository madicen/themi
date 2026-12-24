"""SG11: the helper's side panel. It asks which product and where from, and takes items off
the list Themi keeps; each change can be undone."""

from __future__ import annotations

import httpx
import pytest

from tests.fakes.gmail_api import FakeGmail
from tests.fakes.safeway_helper import FakeSafewayHelper
from tests.scenarios.harness import Scenario
from tests.scenarios.test_safeway import connect, on_the_list, safeway, to_buy
from tests.scenarios.test_safeway_vague import REESES, dec_8
from tests.scenarios.test_triage import inbox
from themi_home import keys

__all__ = ["inbox"]  # the fixture


async def names(helper: FakeSafewayHelper) -> list[str]:
    return [i["name"] for i in (await helper.shopping_list())["items"]]


def needed(scenario: Scenario) -> list[str]:
    return [g.name for g in scenario.app.services.get(keys.groceries).needed()]


async def test_a_vague_item_offers_what_they_buy(
    scenario: Scenario, site: httpx.AsyncClient, inbox: FakeGmail
) -> None:
    await dec_8(scenario, inbox)
    helper = FakeSafewayHelper(site, await connect(scenario, site))
    on_the_list(scenario, "cereal", "bananas")
    cereal, bananas = (await helper.shopping_list())["items"]
    assert cereal["ask"] is True
    offered = {p["name"]: (p["qty"], p["times"]) for p in cereal["products"]}
    assert len(offered) == 3
    assert offered[REESES] == (2, 1)
    assert "ask" not in bananas


async def test_removing_an_item_takes_it_off_the_grocery_list(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    helper = FakeSafewayHelper(site, await connect(scenario, site))
    on_the_list(scenario, "eggs", "2 oat milk", "oat milk")
    changed = (await helper.change("oat milk", "remove")).json()
    assert [i["name"] for i in changed["items"]] == ["eggs"]
    assert needed(scenario) == ["eggs"]  # both lines the panel showed as one
    assert (await helper.change("oat milk", "undo")).status_code == 200
    assert sorted(needed(scenario)) == ["2 oat milk", "eggs", "oat milk"]
    assert (await helper.change("oat milk", "undo")).status_code == 422  # once


async def test_already_have_it_says_so_in_the_pantry(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    helper = FakeSafewayHelper(site, await connect(scenario, site))
    on_the_list(scenario, "eggs")
    assert (await helper.change("eggs", "have")).status_code == 200
    assert needed(scenario) == []
    row = scenario.app.db.one("SELECT status FROM pantry_items WHERE name = 'eggs'")
    assert row is not None and row["status"] == "plenty"


async def test_a_thing_to_buy_is_ticked_off_and_back(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    helper = FakeSafewayHelper(site, await connect(scenario, site))
    to_buy(scenario, batteries="Safeway", lamp="Amazon")
    assert await names(helper) == ["batteries"]
    assert (await helper.change("lamp", "remove")).status_code == 422  # not on the cart's list
    assert (await helper.change("batteries", "remove")).json()["items"] == []
    assert (await helper.change("batteries", "undo")).status_code == 200
    assert await names(helper) == ["batteries"]


async def test_from_another_store_leaves_the_cart_but_not_the_list(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    helper = FakeSafewayHelper(site, await connect(scenario, site))
    on_the_list(scenario, "pound plus bar", "eggs")
    assert (await helper.shopping_list())["unplaced"] == ["pound plus bar", "eggs"]
    assert (await helper.change("pound plus bar", "store", store="Mars")).status_code == 422
    placed = await helper.change("pound plus bar", "store", store="another store")
    assert [i["name"] for i in placed.json()["items"]] == ["eggs"]
    assert needed(scenario) == ["pound plus bar", "eggs"]
    assert (await helper.change("pound plus bar", "undo")).status_code == 200
    assert safeway(scenario).store_of("pound plus bar") is None
    # Safeway after all: it stays, and isn't asked about again
    again = (await helper.change("pound plus bar", "store", store="Safeway")).json()
    assert [i["name"] for i in again["items"]] == ["pound plus bar", "eggs"]
    assert again["unplaced"] == ["eggs"]


@pytest.mark.parametrize(
    "body",
    [[], {"do": "remove"}, {"name": 3, "do": "remove"}, {"name": "x" * 81, "do": "remove"},
     {"name": "eggs", "do": "add"}, {"name": "milk", "do": "remove"},
     {"name": "eggs", "do": "undo"},
     {"name": "milk", "do": "store", "store": "Safeway"}, {"name": "eggs", "do": "store"}],
)  # fmt: skip
async def test_bad_changes_are_refused(
    scenario: Scenario, site: httpx.AsyncClient, body: object
) -> None:
    helper = FakeSafewayHelper(site, await connect(scenario, site))
    on_the_list(scenario, "eggs")
    url = "/api/safeway/list/change"
    assert (await site.post(url, headers=helper.headers, json=body)).status_code == 422
    assert needed(scenario) == ["eggs"]


async def test_a_change_needs_the_token_and_undo_is_each_persons_own(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    helper = FakeSafewayHelper(site, await connect(scenario, site))
    on_the_list(scenario, "eggs")
    assert (await FakeSafewayHelper(site, "swh_no").change("eggs", "remove")).status_code == 401
    assert (await helper.change("eggs", "remove")).status_code == 200
    other = FakeSafewayHelper(site, await connect(scenario, site, "Husband"))
    assert (await other.change("eggs", "undo")).status_code == 422


async def test_a_new_pick_is_learned_only_once_someone_says_yes(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    helper = FakeSafewayHelper(site, await connect(scenario, site))
    orders = scenario.app.services.get(keys.safeway_orders)
    nori = {"id": "960000021", "name": "Gimme Sushi Nori - 0.8 Oz", "size": "0.8 Oz"}
    ask = {"check": True, "items": [{"name": "nori", "results": [nori]}]}
    scenario.primary.queue_structured({"picks": [{"item": 1, "result": 1}]})
    assert (await helper.pick(ask)).json() == {"picks": [{"name": "nori", "id": "960000021"}]}
    assert orders.known("nori") == []  # skipped or closed: not next time's product

    await site.put(
        "/api/safeway/products", headers=helper.headers, json={"name": "nori", "product": nori}
    )
    [known] = orders.known("nori")
    assert known.evidence == "chosen"
    # found by a search again, it's what they picked, so there's nothing to ask
    scenario.primary.queue_structured({"picks": [{"item": 1, "result": 1}]})
    assert (await helper.pick(ask)).json()["picks"][0]["known"] is True
