"""RC9: the Recipes pages list cookbooks, then a book's sections, then a section's recipes,
and each page's search looks in what's open. The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

import re

import httpx
import pytest

from tests.fixtures.cookbook import COOKBOOK_ID, load, recipe
from tests.fixtures.web import sign_in
from tests.scenarios.harness import Scenario
from themi_home.cookbook import Line, lines_json

BOOK = "/recipes/book/cookbook"


@pytest.fixture
async def signed_in(scenario: Scenario, site: httpx.AsyncClient) -> str:
    load(scenario.app.services)
    return await sign_in(scenario, site, "Erin")


def titles(page: str) -> list[str]:
    return re.findall(r'<span class="row-title">(.*?)</span>', page)


def headings(page: str) -> list[str]:
    return [re.sub(r"<.*?>", "", h).strip() for h in re.findall(r"<h2.*?>(.*?)</h2>", page)]


def on_the_web(scenario: Scenario, name: str = "Vegan Brownies") -> None:
    """A recipe kept from a page, and saved to no doc."""
    at = "2026-10-20T00:00:00Z"
    scenario.app.db.execute(
        "INSERT INTO recipes (key, source, url, name, ingredients, steps, created_at, updated_at) "
        "VALUES (?, 'web', 'https://recipes.example/brownies', ?, ?, ?, ?, ?)",
        (f"web:{name}", name, lines_json([Line("1 Cup cocoa")]), lines_json([Line("Bake it.")]),
         at, at),
    )  # fmt: skip


async def test_the_first_page_is_the_cookbooks(
    scenario: Scenario, site: httpx.AsyncClient, signed_in: str
) -> None:
    page = (await site.get("/recipes")).text
    assert titles(page) == ["Madicen Family Cookbook"]
    assert "13 recipes and 3 charts in 7 sections" in page
    assert "Alfredo Sauce" not in page  # a level down
    on_the_web(scenario)
    page = (await site.get("/recipes")).text
    assert titles(page) == ["Madicen Family Cookbook", "From the web"]
    assert "14 recipes and 3 charts in 2 places" in page


async def test_a_book_shows_its_sections(
    scenario: Scenario, site: httpx.AsyncClient, signed_in: str
) -> None:
    page = (await site.get(BOOK)).text
    assert "<h1>Madicen Family Cookbook</h1>" in page
    assert f"https://docs.google.com/document/d/{COOKBOOK_ID}/edit" in page
    assert headings(page) == ["Sections", "Need a look"]
    assert "Desserts" in titles(page) and f'href="{BOOK}?section=Desserts"' in page
    assert "two Ingredients headings" in page


async def test_a_section_shows_its_recipes(
    scenario: Scenario, site: httpx.AsyncClient, signed_in: str
) -> None:
    page = (await site.get(BOOK, params={"section": "Desserts"})).text
    assert "<h1>Desserts</h1>" in page and "Ube Gelato" in titles(page)
    assert "Pancakes" not in page and "Need a look" not in page
    assert re.search(r"\d+ ingredients · \d+ steps", page)
    assert '<a class="chip selected" href="/recipes/book/cookbook?section=Desserts"' in page
    assert f'<a href="{BOOK}">Madicen Family Cookbook</a>' in page  # the way back


async def test_every_recipe_can_be_reached(
    scenario: Scenario, site: httpx.AsyncClient, signed_in: str
) -> None:
    scenario.app.db.execute("UPDATE recipes SET section = '' WHERE name = 'Pancakes'")
    page = (await site.get(BOOK)).text
    assert headings(page) == ["Sections", "Not in a section 1", "Need a look"]
    reached = set(re.findall(r"/recipes/\d+", page))
    for href in re.findall(rf'href="({BOOK}\?section=[^"]+)"', page):
        reached |= set(re.findall(r"/recipes/\d+", (await site.get(href)).text))
    ids = scenario.app.db.query("SELECT id FROM recipes WHERE removed_at IS NULL")
    assert reached == {f"/recipes/{r['id']}" for r in ids}


async def test_a_book_with_one_section_is_its_recipes(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    load(
        scenario.app.services,
        [("T", "Small"), ("H1", "Sides"), *recipe("Rice", ["1 Cup rice"], ["Boil it."])],
    )
    await sign_in(scenario, site, "Erin")
    page = (await site.get(BOOK)).text
    assert titles(page) == ["Rice"] and "1 ingredient · 1 step" in page
    assert "Sections" not in headings(page)


async def test_a_web_recipe_is_in_no_book(
    scenario: Scenario, site: httpx.AsyncClient, signed_in: str
) -> None:
    on_the_web(scenario)
    assert titles((await site.get("/recipes/book/web")).text) == ["Vegan Brownies"]
    book = (await site.get(BOOK)).text
    assert "Vegan Brownies" not in book and "13 recipes" in book


async def test_the_search_looks_in_whats_open(
    scenario: Scenario, site: httpx.AsyncClient, signed_in: str
) -> None:
    on_the_web(scenario, "Chickpea Brownies")
    page = (await site.get("/recipes", params={"q": "chickpeas"})).text
    assert headings(page) == ["From the web 1", "Madicen Family Cookbook 1"]
    assert titles(page) == ["Chickpea Brownies", "Chana Masala"]
    assert "Has " in page and "chickpeas" in page  # the line it was found by
    page = (await site.get(BOOK, params={"q": "chickpeas"})).text
    assert titles(page) == ["Chana Masala"]  # this book only, under its section
    page = (await site.get(BOOK, params={"q": "chickpeas", "section": "Desserts"})).text
    assert titles(page) == [] and 'Nothing matches "chickpeas".' in page


async def test_the_old_addresses(
    scenario: Scenario, site: httpx.AsyncClient, signed_in: str
) -> None:
    old = await site.get("/recipes", params={"section": "Desserts", "q": "gelato"})
    assert old.headers["location"] == f"{BOOK}?section=Desserts&q=gelato"
    gone = await site.get("/recipes/book/b99")
    assert gone.headers["location"] == "/recipes"
    renamed = (await site.get(BOOK, params={"section": "Puddings"})).text
    assert "Sections" in headings(renamed)  # the doc's section has another name now


async def test_no_cookbook_yet(scenario: Scenario, site: httpx.AsyncClient) -> None:
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/recipes")).text
    assert "No cookbook doc yet" in page and titles(page) == []
    assert 'id="web"' in page  # the web's setting is there all the same


async def test_signed_out_sees_no_book(scenario: Scenario, site: httpx.AsyncClient) -> None:
    load(scenario.app.services)
    page = await site.get(BOOK)
    assert page.status_code in (302, 303, 401) and "Desserts" not in page.text
