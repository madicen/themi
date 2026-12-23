"""WS4: Lists as the mock draws it: the lists down the side and the open one beside them (on
a phone, one then the other), why each grocery is there, groceries by where they come from,
a tick into "Ticked" with Undo, and the Safeway cart when Safeway is on."""

from __future__ import annotations

from types import SimpleNamespace

import httpx

from tests.fakes.wiring import family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import flash, sign_in, undo_of, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_lists import items, named, packing_list
from tests.scenarios.test_pantry import groceries
from tests.scenarios.test_web_chat import signed_in
from themi.app import build_app
from themi.core import keys


def open_part(page: str) -> str:
    return page[page.index('<div class="lists-open">') :]


def side_part(page: str) -> str:
    return page[page.index('<nav class="lists-side"') : page.index('<div class="lists-open">')]


async def test_the_lists_down_the_side_and_the_open_one_beside_them(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await packing_list(scenario)
    groceries(scenario).add(["eggs"], by=scenario.member("Erin"))
    await sign_in(scenario, site, "Erin")
    nl = named(scenario, "Erin", "packing")
    page = (await site.get("/lists")).text
    side = side_part(page)
    assert 'class="list-card current" href="/lists?open=groceries#groceries"' in side
    assert "1 to get · Everyone's" in side and "Packing for the trip" in side
    assert "3 left · Everyone's" in side
    assert 'id="groceries"' in open_part(page) and "sunscreen" not in page
    assert 'class="lists-page"' in page  # nothing picked: a phone shows the lists first
    picked = (await site.get(f"/lists?open={nl.id}")).text
    assert 'class="lists-page chosen"' in picked  # picked: a phone shows it on its own
    assert '<a class="all-lists" href="/lists">\u2039 All lists</a>' in picked
    assert "sunscreen" in open_part(picked) and 'id="groceries"' not in open_part(picked)
    assert f'href="/lists?open={nl.id}#list-{nl.id}" aria-current="true"' in picked
    add = open_part(picked).index(f'action="/lists/{nl.id}/add"')
    assert add < open_part(picked).index("sunscreen")  # the add box at the top


async def test_a_personal_list_says_its_just_yours(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    await site.post("/lists", data={"csrf": csrf, "name": "Gift ideas", "personal": "on"})
    page = (await site.get("/lists")).text
    assert "Empty · Just yours" in side_part(page)


async def test_why_each_grocery_is_there(scenario: Scenario, site: httpx.AsyncClient) -> None:
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    g = groceries(scenario)
    g.add(["lasagna sheets"], by=erin, why="for Lasagna")
    g.add(["rice"], by=None, why="running low")
    g.add(["coffee"], by=husband)
    g.add(["eggs"], by=erin)
    await sign_in(scenario, site, "Erin")
    page = open_part((await site.get("/lists")).text)
    assert 'lasagna sheets <span class="why">for Lasagna</span>' in page
    assert 'rice <span class="why">running low</span>' in page
    assert 'coffee <span class="why">added by Husband</span>' in page
    assert "eggs</button>" in page  # her own: nothing to explain


async def test_a_recipe_idea_says_its_for_the_recipe(scenario: Scenario) -> None:
    """The reason comes in with the staged add: what an idea's button puts on the list."""
    from themi_home.groceries import CATEGORY, EXECUTOR

    erin = scenario.member("Erin")
    await scenario.app.services.autonomy.stage(
        CATEGORY, erin, "Basil for the grocery list",
        {"items": ["basil"], "why": "for Pesto pasta"}, EXECUTOR, requested=True,
    )  # fmt: skip
    (item,) = groceries(scenario).needed()
    assert item.name == "basil" and item.reason == "for Pesto pasta"


async def test_groceries_by_where_they_usually_come_from(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin = scenario.member("Erin")
    groceries(scenario).add(["eggs", "batteries", "bread"], by=erin)
    buying = scenario.app.services.get(keys.buying)
    buying.remember("eggs", store="Safeway")
    buying.remember("batteries", store="Costco")
    await sign_in(scenario, site, "Erin")
    page = open_part((await site.get("/lists")).text)
    order = [page.index(w) for w in ("Costco", "batteries", "Safeway", "eggs", "Anywhere", "bread")]
    assert order == sorted(order)


async def test_without_homes_the_groceries_are_one_list(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    groceries(scenario).add(["eggs"], by=scenario.member("Erin"))
    await sign_in(scenario, site, "Erin")
    page = open_part((await site.get("/lists")).text)
    assert '<h3 class="store">' not in page and "eggs" in page


async def test_ticked_folds_with_undo_and_clears(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await packing_list(scenario)
    csrf = await sign_in(scenario, site, "Erin")
    nl = named(scenario, "Erin", "packing")
    hats = next(i for i in nl.items if i.name == "hats")
    ticked = await site.post(
        f"/lists/{nl.id}/items/{hats.id}/tick", data={"csrf": csrf, "done": "1"}
    )
    page = await flash(site, ticked.headers["location"])
    assert "Ticked hats." in page
    fold = page[page.index('<details class="fold ticked">') :]
    assert 'Ticked <span class="count">1</span>' in fold and "hats" in fold
    assert "Clear the ticked ones" in fold
    action, fields = undo_of(page)
    assert action == f"/lists/{nl.id}/items/{hats.id}/back"
    back = await site.post(action, data=fields)
    assert "hats is back on Packing for the trip." in await flash(site, back.headers["location"])
    assert ("hats", False) in items(scenario, "Erin", "packing")
    await site.post(f"/lists/{nl.id}/items/{hats.id}/tick", data={"csrf": csrf, "done": "1"})
    await site.post(f"/lists/{nl.id}/clear", data={"csrf": csrf})
    assert ("hats", True) not in items(scenario, "Erin", "packing")
    again = await site.post(action, data=fields)  # cleared: nothing to put back
    assert "isn&#39;t on a list you can see any more" in await flash(
        site, again.headers["location"]
    )


async def test_the_safeway_cart_from_the_list(scenario: Scenario, site: httpx.AsyncClient) -> None:
    groceries(scenario).add(["eggs"], by=scenario.member("Erin"))
    await sign_in(scenario, site, "Erin")
    page = open_part((await site.get("/lists")).text)
    assert 'action="/safeway/fill"' in page and "Fill the Safeway cart" in page
    assert '<input type="hidden" name="back" value="lists">\n      <button>Fill' in page


async def test_without_safeway_theres_no_cart_to_fill(family: SeededFamily) -> None:
    modules = [
        m for m in family_modules() if not m.name.startswith("safeway") and m.name != "telegram"
    ]
    app = build_app(family.db, family.store.cipher, None, modules=modules)
    assert app.services.maybe(keys.groceries) is not None
    app.services.get(keys.groceries).add(["eggs"], by=family.erin)
    async with web_client(SimpleNamespace(app=app)) as site:  # type: ignore[arg-type]
        await signed_in(site, app, family.erin)
        page = (await site.get("/lists")).text
        assert "eggs" in page and "/safeway/fill" not in page
