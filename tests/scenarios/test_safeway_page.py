"""WS16: the Safeway page. The helper's state is one row (who connected it, when it last
checked in, its last fill); what the cart buys and own search words are tabs; the open row of
an item has Always this one, Not this one, Search for something else and "The same thing as"."""

from __future__ import annotations

import re

import httpx

from tests.fakes.safeway_helper import FakeSafewayHelper
from tests.fixtures.web import flash, sign_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_safeway import ask_for_cart, connect, on_the_list, safeway
from themi_home import keys


def state(page: str) -> str:
    start = page.index('id="helper-state"')
    return re.sub(r"\s+", " ", page[start : page.index("</section>", start)])


def row_of(page: str, item: str) -> str:
    start = page.index(f'<span class="row-title">{item}')
    end = page.find('<div class="row-item', start)
    return page[start : end if end > 0 else len(page)]


def text(page: str) -> str:
    return page.replace("&#39;", "'")


async def test_the_state_row_never_connected(scenario: Scenario, site: httpx.AsyncClient) -> None:
    await sign_in(scenario, site, "Erin")
    row = state((await site.get("/safeway")).text)
    assert "Not connected" in row and "No fill yet." in row


async def test_the_state_row_never_checked_in_then_checked_in(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    token = await connect(scenario, site)
    row = text(state((await site.get("/safeway")).text))
    assert "Connected by Erin" in row and "Hasn't checked in yet" in row
    helper = FakeSafewayHelper(site, token)
    await helper.claim()
    row = state((await site.get("/safeway")).text)
    assert "Last checked in" in row


async def test_the_state_row_after_a_fill(scenario: Scenario, site: httpx.AsyncClient) -> None:
    token = await connect(scenario, site)
    helper = FakeSafewayHelper(site, token)
    on_the_list(scenario, "eggs", "2 oat milk", "bananas")
    await ask_for_cart(scenario)
    await scenario.tap("Erin", "Go ahead")
    await helper.fill({"oat milk": "out_of_stock"})
    assert safeway(scenario).last_fill() is not None
    row = state((await site.get("/safeway")).text)
    assert "Last fill:" in row and "2 of 3 added." in row


async def test_the_tabs(scenario: Scenario, site: httpx.AsyncClient) -> None:
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/safeway")).text
    assert '<div class="tab-panel" id="tab-buys">' in page
    assert '<div class="tab-panel" id="tab-words" hidden>' in page
    page = (await site.get("/safeway?tab=words")).text
    assert '<div class="tab-panel" id="tab-words">' in page
    assert '<a href="/safeway?tab=words" aria-current="true">Own search words</a>' in page


async def test_each_choice_on_the_open_row(scenario: Scenario, site: httpx.AsyncClient) -> None:
    orders = scenario.app.services.get(keys.safeway_orders)
    orders.learn_pick("oat milk", {"id": "1", "name": "Oatly Oatmilk - 64 Oz"}, "guessed")
    orders.learn_pick("oat milk", {"id": "2", "name": "Planet Oat Oatmilk - 52 Oz"}, "chosen")
    csrf = await sign_in(scenario, site, "Erin")
    row = row_of((await site.get("/safeway")).text, "oat milk")
    for action in ("/safeway/items/always", "/safeway/items/not-this", "/safeway/products/search"):
        assert f'action="{action}"' in row, action
    assert "Search for something else" in row
    planet = "Planet Oat Oatmilk - 52 Oz"
    always = {"csrf": csrf, "item": "oat milk", "product": planet}
    await site.post("/safeway/items/always", data=always)
    choice = orders.choice("oat milk")
    assert choice is not None and choice.said
    await site.post("/safeway/items/not-this",
                    data={"csrf": csrf, "product": "Planet Oat Oatmilk - 52 Oz"})  # fmt: skip
    choice = orders.choice("oat milk")
    assert choice is not None and choice.product_name == "Oatly Oatmilk - 64 Oz"
    search = {"csrf": csrf, "name": "oat milk", "words": "oat milk barista"}
    searched = await site.post("/safeway/products/search", data=search)
    assert searched.status_code == 303
    assert "the helper searches for “oat milk barista”" in await flash(site, "/safeway")
    product = safeway(scenario).product("oat milk")
    assert product is not None and product.search_words == "oat milk barista"


async def test_merging_from_the_item(scenario: Scenario, site: httpx.AsyncClient) -> None:
    orders = scenario.app.services.get(keys.safeway_orders)
    orders.learn_pick("oat milk", {"id": "1", "name": "Oatly Oatmilk - 64 Oz"}, "guessed")
    orders.learn_pick("oatmilk", {"id": "2", "name": "Planet Oat Oatmilk - 52 Oz"}, "guessed")
    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get("/safeway")).text
    row = row_of(page, "oat milk")
    assert '<input type="hidden" name="from" value="oat milk">' in row
    assert "The same thing as" in row and '<option value="oatmilk">' in row
    assert '<option value="oat milk">' not in row  # not itself
    assert 'placeholder="Merge this item…"' not in page  # no blank boxes at the bottom
    await site.post("/safeway/items/merge",
                    data={"csrf": csrf, "from": "oat milk", "into": "oatmilk"})  # fmt: skip
    assert [item for item, _, _ in orders.history()] == ["oatmilk"]


async def test_moving_one_product_to_what_it_is(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    """SG10: tortillas matched to "bagel" get an item of their own; the bagels stay."""
    orders = scenario.app.services.get(keys.safeway_orders)
    tortillas = "Signature SELECT Flour Tortillas - 19.2 Oz"
    orders.map_product(tortillas, "bagel")
    csrf = await sign_in(scenario, site, "Erin")
    assert "It's something else" not in (await site.get("/safeway")).text  # its only product
    orders.map_product("Dave's Bagel - 16 Oz", "bagel")
    assert "It's something else" in row_of((await site.get("/safeway")).text, "bagel")
    await site.post("/safeway/items/move",
                    data={"csrf": csrf, "product": tortillas, "into": "tortillas"})  # fmt: skip
    assert orders.item_for(tortillas) == "tortillas"
    assert orders.item_for("Dave's Bagel - 16 Oz") == "bagel"


async def test_find(scenario: Scenario, site: httpx.AsyncClient) -> None:
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/safeway")).text
    assert "Find an item" in page and page.count('data-find=""') == 1
    assert page.count("<section data-group>") == 2  # one in each tab, for find.js
