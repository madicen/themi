"""TP11: a cookbook with no Google Doc. A new Kitchen Themi with Private on, where nothing can
go outside; and a family whose Doc's recipes are copied into Themi."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace

import httpx
import pytest

from tests.fakes.gdocs_api import FakeGdocs
from tests.fixtures.cookbook import COOKBOOK_ID
from tests.fixtures.households import House
from tests.fixtures.web import csrf_of, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_cookbook import choose
from tests.scenarios.test_cookbook import linked as linked  # a fixture
from themi.web.auth import WebAuth
from themi_home import keys
from themi_home.connectors.recipe_page import PageRecipe
from themi_home.cookbook_edit import Op
from themi_home.recipes import Recipe

SOUP = {
    "name": "Lentil Soup", "section": "Soups", "makes": "4",
    "ingredients": "1 cup red lentils\n2 carrots", "steps": "Fry the carrots.\nSimmer it.",
    "notes": "", "source": "Grandma",
}  # fmt: skip


@pytest.fixture
def kitchen() -> House:
    return House("Number 9", "Ash", template="kitchen", private=True)


@asynccontextmanager
async def signed_in(house: House, name: str) -> AsyncIterator[httpx.AsyncClient]:
    async with web_client(SimpleNamespace(app=house.app)) as site:  # type: ignore[arg-type]
        await site.post(f"/login/{WebAuth(house.store).create_link_token(house.member(name))}")
        yield site


def kept_as(house: House, recipe_id: int) -> Recipe:
    recipe = house.app.services.get(keys.recipes).get(recipe_id)
    assert recipe is not None
    return recipe


async def save(client: httpx.AsyncClient, **changed: str) -> httpx.Response:
    csrf = csrf_of((await client.get("/recipes/type")).text)
    return await client.post("/recipes/save", data={"csrf": csrf, **SOUP, **changed})


async def test_a_pasted_recipe_is_checked_then_kept(kitchen: House) -> None:
    async with signed_in(kitchen, "Ash") as client:
        page = (await client.get("/recipes")).text
        assert "No recipes yet" in page and "/accounts" not in page.split("<main")[1]
        csrf = csrf_of((await client.get("/recipes/add")).text)
        pasted = "Lentil Soup\nIngredients\n1 cup red lentils\nSteps\nSimmer it."
        checked = await client.post("/recipes/add/read", data={"csrf": csrf, "text": pasted})
        assert "Check it against what you pasted" in checked.text
        assert 'value="Lentil Soup"' in checked.text
        recipes = kitchen.app.services.get(keys.recipes)
        assert recipes.all() == []  # nothing is kept until it's saved

        done = await save(client)
        assert done.status_code == 303
        (kept,) = recipes.all()
        assert kept.own and (kept.name, kept.section, kept.makes) == ("Lentil Soup", "Soups", 4)
        page = (await client.get(done.headers["location"])).text
        assert "red lentils" in page and "Source: Grandma" in page and "In the doc" not in page
        assert "already" in (await save(client)).text  # pressed twice: kept once
        assert len(recipes.all()) == 1
        assert [m.recipe.name for m in recipes.find("lentil soup")] == ["Lentil Soup"]


async def test_editing_taking_out_and_putting_back(kitchen: House) -> None:
    async with signed_in(kitchen, "Ash") as client:
        at = (await save(client)).headers["location"]
        page = (await client.get(f"{at}/edit")).text
        assert "1 cup red lentils\n2 carrots" in page
        csrf = csrf_of(page)
        changed = {"csrf": csrf, **SOUP, "ingredients": "2 cups red lentils", "section": "Stews"}
        assert (await client.post(f"{at}/edit", data=changed)).status_code == 303
        recipes = kitchen.app.services.get(keys.recipes)
        (kept,) = recipes.all()
        assert kept.section == "Stews" and [i.text for i in kept.ingredients] == [
            "2 cups red lentils"
        ]
        empty = await client.post(f"{at}/edit", data={**changed, "steps": ""})
        assert empty.status_code == 400 and "2 cups red lentils" in empty.text  # still typed

        await client.post(f"{at}/remove", data={"csrf": csrf})
        assert recipes.all() == [] and "Undo" in (await client.get("/recipes")).text
        await client.post(f"{at}/remove", data={"csrf": csrf, "back": "1"})
        assert [r.name for r in recipes.all()] == ["Lentil Soup"]


async def test_a_note_from_cooking_changes_it_and_can_be_undone(kitchen: House) -> None:
    async with signed_in(kitchen, "Ash") as client:
        await save(client)
    services = kitchen.app.services
    recipes, cooking = services.get(keys.recipes), services.get(keys.cooking)
    notes = cooking.notes
    assert notes is not None and notes.edits is not None
    ash = kitchen.member("Ash")
    (kept,) = recipes.all()
    note = notes.add_on_page(kept, ash, line=0, said="needs 2 cups of lentils")
    assert note is not None
    op = Op("replace_line", old="1 cup red lentils", new=("2 cups red lentils",))
    notes.change(note, kind="change", proposal=json.dumps({"ops": [op.to_json()]}))
    done = await notes.edits.stage(ash, notes.get(note.id))
    assert done.action.status == "done" and "in the cookbook" in done.message
    assert kept_as(kitchen, kept.id).ingredients[0].text == "2 cups red lentils"
    edit = services.store.db.scalar("SELECT MAX(id) FROM cookbook_edits")
    assert (await notes.edits.stage_undo(ash, edit)).action.status == "done"
    assert kept_as(kitchen, kept.id).ingredients[0].text == "1 cup red lentils"


async def test_a_picture_is_read_at_home_then_checked(kitchen: House) -> None:
    """Private keeps web recipes off; a model at home that can see still reads a picture."""
    async with signed_in(kitchen, "Ash") as client:
        assert "from a picture" not in (await client.get("/recipes/add")).text  # it can't see
    ash = kitchen.member("Ash")
    (server,) = kitchen.app.ai_settings.backends(ash.id)
    kitchen.app.ai_settings.update_backend(ash, server.id, supports_images=True)
    kitchen.primary.queue_structured(
        {"name": "Plum Cake", "ingredients": ["1 cup plums"], "steps": ["Bake."], "makes": 8}
    )
    async with signed_in(kitchen, "Ash") as client:
        page = (await client.get("/recipes/add")).text
        assert "Or read it from a picture" in page
        sent = await client.post(
            "/recipes/add/read", data={"csrf": csrf_of(page), "text": ""},
            files={"pictures": ("cake.jpg", b"jpeg", "image/jpeg")},
        )  # fmt: skip
    assert "Check it against your picture" in sent.text and 'value="Plum Cake"' in sent.text
    assert kitchen.app.services.get(keys.recipes).all() == []


async def test_a_web_recipe_they_liked_goes_in_after_a_yes() -> None:
    kitchen = House("Number 9", "Ash", template="kitchen")
    services = kitchen.app.services
    ash = kitchen.member("Ash")
    found = PageRecipe(name="Brownies", ingredients=["1 cup flour"], steps=[("", "Bake.")],
                       makes=12, site="plants.example")  # fmt: skip
    web = services.get(keys.web_recipes).keep("https://plants.example/b", found)
    saver, recipes = services.get(keys.cookbook_save), services.get(keys.recipes)
    said = await saver.offer(ash, web)  # no sections yet, so it doesn't ask which
    assert said.startswith("Here's how it would go in the cookbook:")
    assert not kept_as(kitchen, web.id).own  # not without the yes
    await kitchen.app.outbox.flush()
    await kitchen.tap("Ash", "Go ahead")
    kept = kept_as(kitchen, web.id)
    assert kept.own and kept.source == "doc" and kept.makes == 12
    assert recipes.link(kept) == "https://plants.example/b"


async def test_the_whole_cookbook_as_a_file(kitchen: House) -> None:
    async with signed_in(kitchen, "Ash") as client:
        await save(client)
        got = await client.get("/recipes/export")
    assert "attachment" in got.headers["content-disposition"]
    assert "## Soups" in got.text and "### Lentil Soup" in got.text
    assert "- 1 cup red lentils" in got.text and "2. Simmer it." in got.text
    assert "Makes 4" in got.text and "Source: Grandma" in got.text


async def test_a_docs_recipes_are_copied_and_the_doc_is_left_alone(
    scenario: Scenario, linked: FakeGdocs, site: httpx.AsyncClient
) -> None:
    csrf = csrf_of((await choose(scenario, site)).text)
    recipes = scenario.app.services.get(keys.recipes)
    before = [(r.id, r.name, r.section, r.ingredients) for r in recipes.all(include_charts=True)]
    text = linked.paragraphs(COOKBOOK_ID)
    assert "Add a recipe<" not in (await site.get("/recipes")).text  # the Doc's household: as ever
    assert (await site.get("/recipes/type")).status_code == 303

    await site.post("/recipes/keep-here", data={"csrf": csrf})
    after = [(r.id, r.name, r.section, r.ingredients) for r in recipes.all(include_charts=True)]
    assert after == before and all(r.own for r in recipes.all())
    await recipes.sync_all()  # nothing's read any more, and nothing's written
    assert linked.paragraphs(COOKBOOK_ID) == text
    assert "Add a recipe" in (await site.get("/recipes")).text

    # The same Doc chosen again: each recipe is the Doc's once more, not there twice.
    await choose(scenario, site)
    again = [(r.id, r.name, r.section, r.ingredients) for r in recipes.all(include_charts=True)]
    assert again == before and not any(r.own for r in recipes.all())
