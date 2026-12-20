"""RC6: the website's Recipes page (CK1: [Cook] opens the cook screen on /session). The clock
starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

import re

import httpx
import pytest

from tests.fixtures.cookbook import load
from tests.fixtures.web import sign_in, unbold
from tests.scenarios.harness import Scenario
from themi_home import keys
from themi_home.cooking import Cooking
from themi_home.web_recipes import WebRecipesSettings


@pytest.fixture
async def signed_in(scenario: Scenario, site: httpx.AsyncClient) -> str:
    load(scenario.app.services)
    return await sign_in(scenario, site, "Erin")


def recipe_id(scenario: Scenario, name: str) -> int:
    return int(scenario.app.db.scalar("SELECT id FROM recipes WHERE name = ?", (name,)))


async def test_a_recipe_scaled(scenario: Scenario, site: httpx.AsyncClient, signed_in: str) -> None:
    pancakes = recipe_id(scenario, "Pancakes")
    page = await site.get(f"/recipes/{pancakes}", params={"scale": "double"})
    assert "3 Cups (360 grams) white whole wheat flour" in unbold(page.text)
    assert "Doubled" in page.text
    assert "Pan size and times may need changing." in page.text
    asked = await site.get(f"/recipes/{pancakes}", params={"scale": "for 6"})
    assert "doesn&#39;t say how many it makes" in asked.text


async def test_a_recipes_page(scenario: Scenario, site: httpx.AsyncClient, signed_in: str) -> None:
    """RC10: where it is, how much there is to it, its amounts bold, and the way to cook it."""
    page = (await site.get(f"/recipes/{recipe_id(scenario, 'Alfredo Sauce')}")).text
    assert '<a href="/recipes/book/cookbook?section=Ingredients">Ingredients</a> \u203a ' in page
    assert "9 ingredients · 3 steps" in page and ">In the doc</a>" in page
    assert "<strong>2</strong> garlic cloves, peeled and left whole" in page
    assert ">Cook this</button>" in page and ">Add to grocery list</button>" in page
    assert 'value="" aria-pressed="true">1\u00d7</button>' in page
    assert "Makes <input" not in page  # the recipe doesn't say


async def test_the_amount_goes_with_the_buttons(
    scenario: Scenario, site: httpx.AsyncClient, signed_in: str
) -> None:
    pancakes = recipe_id(scenario, "Pancakes")
    page = (await site.get(f"/recipes/{pancakes}", params={"scale": "double"})).text
    assert ">Cook this, 2\u00d7</button>" in page
    assert "<strong>2 Tbsp + 2 tsp</strong> baking powder" in page
    buttons = page.split('<div class="recipe-moves">')[1].split("</header>")[0]
    assert buttons.count('type="hidden" name="scale" value="double"') == 2
    scenario.app.db.execute("UPDATE recipes SET yield_count = 4 WHERE id = ?", (pancakes,))
    page = (await site.get(f"/recipes/{pancakes}", params={"scale": "6"})).text
    assert re.search(r'Makes <input[^>]* value="6"', page) and ">Cook this for 6</button>" in page
    assert "<strong>2¼ Cups (270 grams)</strong> white whole wheat flour" in page
    page = (await site.get(f"/recipes/{pancakes}", params={"scale": "half"})).text
    assert re.search(r'Makes <input[^>]* value="2"', page) and ">Cook this, ½</button>" in page


async def test_a_charts_page_is_its_table(
    scenario: Scenario, site: httpx.AsyncClient, signed_in: str
) -> None:
    page = (await site.get(f"/recipes/{recipe_id(scenario, 'Roasted Vegetables')}")).text
    assert '<table class="chart">' in page and '<th scope="col">' in page
    for left_out in ("Cook this", "Add to grocery list", "Save as a picture", "aria-pressed"):
        assert left_out not in page


async def test_without_the_cooking_modules_theres_nothing_to_press(
    scenario: Scenario, site: httpx.AsyncClient, signed_in: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    services = scenario.app.services
    there = type(services).maybe
    off = (keys.cooking, keys.recipe_groceries)
    monkeypatch.setattr(
        type(services), "maybe", lambda self, key: None if key in off else there(self, key)
    )
    page = (await site.get(f"/recipes/{recipe_id(scenario, 'Pancakes')}")).text
    assert "Flip" in page or "flour" in page
    assert "Cook this" not in page and "Add to grocery list" not in page


async def test_add_to_grocery_list_sends_the_card(
    scenario: Scenario, site: httpx.AsyncClient, signed_in: str
) -> None:
    alfredo = recipe_id(scenario, "Alfredo Sauce")
    scenario.primary.queue_structured(
        {"lines": [{"n": n, "item": i, "quantity": "", "unit": "", "note": "", "optional": False,
                    "staple": i in ("water", "salt", "black pepper")}
                   for n, i in enumerate(["cashews", "water", "garlic", "miso", "lemon juice",
                                          "salt", "nutmeg", "onion powder", "black pepper"], 1)]}
    )  # fmt: skip
    response = await site.post(
        f"/recipes/{alfredo}/groceries", data={"csrf": signed_in, "scale": ""}
    )
    assert response.status_code == 303
    assert scenario.inbox("Erin")[-1].startswith("For Alfredo Sauce, the grocery list would get")


async def test_cook_this_opens_the_cook_screen(
    scenario: Scenario, site: httpx.AsyncClient, signed_in: str
) -> None:
    """CK1 retired RC6's kitchen view: [Cook] lands on /session, the cook screen. F41b (bug
    #198) changed what chat sees: started here, nothing reaches it (CK1 sent the card and
    every tap edited it)."""
    ranch = recipe_id(scenario, "Silken Tofu Ranch Dressing")
    items = ["silken tofu", "water", "olive oil", "garlic", "onion powder", "salt",
             "apple cider vinegar", "nutritional yeast", "fresh herbs", "peppercorns"]  # fmt: skip
    scenario.primary.queue_structured(
        {"lines": [{"n": n, "item": i, "quantity": "", "unit": "", "note": "", "optional": False,
                    "staple": False} for n, i in enumerate(items, 1)]}
    )  # fmt: skip
    cooked = await site.post(f"/recipes/{ranch}/cook", data={"csrf": signed_in, "scale": ""})
    assert cooked.headers["location"] == "/session"
    view = await site.get("/session")
    assert "cook-page" in view.text and "1 package silken tofu (12.3oz) firm" in view.text
    assert scenario.inbox("Erin") == []  # F41b: no card in chat
    session = scenario.app.services.maybe(keys.cooking).current(scenario.member("Erin"))  # type: ignore[union-attr]
    assert session is not None
    scenario.primary.queue_structured({"jobs": []})
    scenario.primary.queue_structured({"steps": []})  # CK2: which lines the step uses
    moved = await site.post(
        f"/session/cook/{session.id}/act", headers={"X-Requested-With": "fetch"},
        data={"csrf": signed_in, "action": "next", "seq": str(session.seq)},
    )  # fmt: skip
    assert moved.json()["step"]["text"].startswith("Blend ingredients together until smooth")
    assert scenario.edits("Erin") == []  # F41b: nothing to edit in chat
    assert (await site.get("/recipes/kitchen")).headers["location"] == "/session"


async def test_only_family_members(scenario: Scenario, site: httpx.AsyncClient) -> None:
    load(scenario.app.services)
    page = await site.get("/recipes", follow_redirects=False)
    assert page.status_code in (302, 303, 401)
    assert "Alfredo Sauce" not in page.text


async def test_the_diet_setting(
    scenario: Scenario, site: httpx.AsyncClient, signed_in: str
) -> None:
    # ST4: a household setting, shown on the page from its model
    assert 'name="web_recipes.vegan" checked' in (await site.get("/recipes")).text
    form = {"csrf": signed_in, "shown": "web_recipes.vegan", "back": "/recipes#web"}
    await site.post("/settings/household", data=form)
    assert not scenario.app.store.household(WebRecipesSettings).vegan
    await site.post("/settings/household", data={**form, "web_recipes.vegan": "on"})
    assert scenario.app.store.household(WebRecipesSettings).vegan


async def test_it_is_on_the_more_page(
    scenario: Scenario, site: httpx.AsyncClient, signed_in: str
) -> None:
    more = await site.get("/more")
    assert 'href="/recipes"' in more.text


# ----- F41b, bug #198: cooking started on the website stays on the screen -------------------


async def cook_on_the_site(
    scenario: Scenario, site: httpx.AsyncClient, signed_in: str
) -> tuple[Cooking, int]:
    """Pancakes from the website's Cook button, as Michael did (session 16)."""
    pancakes = recipe_id(scenario, "Pancakes")
    scenario.primary.queue_structured({"lines": []})
    cooked = await site.post(f"/recipes/{pancakes}/cook", data={"csrf": signed_in, "scale": ""})
    assert cooked.headers["location"] == "/session"
    cooking = scenario.app.services.maybe(keys.cooking)
    assert cooking is not None
    session = cooking.current(scenario.member("Erin"))
    assert session is not None and session.from_page
    return cooking, session.id


async def act(
    scenario: Scenario, site: httpx.AsyncClient, signed_in: str, cooking: Cooking, session_id: int,
    action: str, **form: str,
) -> httpx.Response:  # fmt: skip
    seq = cooking.state(scenario.member("Erin"))["seq"]
    return await site.post(
        f"/session/cook/{session_id}/act", headers={"X-Requested-With": "fetch"},
        data={"csrf": signed_in, "action": action, "seq": str(seq), **form},
    )  # fmt: skip


async def test_cook_on_the_site_sends_nothing_to_chat(
    scenario: Scenario, site: httpx.AsyncClient, signed_in: str
) -> None:
    await cook_on_the_site(scenario, site, signed_in)
    await scenario.app.outbox.flush()
    assert scenario.app.db.query("SELECT text FROM outbox WHERE kind = 'cooking'") == []
    assert scenario.inbox("Erin") == []


async def test_every_tap_on_the_screen_stays_off_chat(
    scenario: Scenario, site: httpx.AsyncClient, signed_in: str
) -> None:
    cooking, session_id = await cook_on_the_site(scenario, site, signed_in)
    scenario.primary.queue_structured({"jobs": []})
    scenario.primary.queue_structured({"steps": []})  # CF1: step 3's links ("dry ingredients")
    scenario.primary.queue_structured({"steps": []})  # CK12: the step titles
    taps = [("next", {}), ("tick", {"n": "0"}), ("untick", {"n": "0"}), ("next", {}),
            ("skip", {}), ("goto", {"to": "3"}), ("stop", {})]  # fmt: skip
    for action, form in taps:
        await act(scenario, site, signed_in, cooking, session_id, action, **form)
    await scenario.app.outbox.flush()
    assert scenario.inbox("Erin") == []
    assert scenario.edits("Erin") == []


async def test_a_timer_set_on_the_screen_still_rings_in_telegram(
    scenario: Scenario, site: httpx.AsyncClient, signed_in: str
) -> None:
    cooking, session_id = await cook_on_the_site(scenario, site, signed_in)
    scenario.primary.queue_structured({"jobs": []})
    scenario.primary.queue_structured({"steps": []})  # CF1: step 3's links ("dry ingredients")
    scenario.primary.queue_structured({"steps": []})  # CK12: the step titles
    for action in ("next", "next", "next"):
        await act(scenario, site, signed_in, cooking, session_id, action)
    await act(scenario, site, signed_in, cooking, session_id, "timer", minutes="1", step="1")
    await scenario.advance(minutes=1)
    await scenario.run_jobs()
    assert [t for t in scenario.inbox("Erin") if t.startswith("Time's up: ")]
    assert not [t for t in scenario.inbox("Erin") if t.startswith("Pancakes: step")]


async def test_asked_in_telegram_it_answers_there(
    scenario: Scenario, site: httpx.AsyncClient, signed_in: str
) -> None:
    cooking, session_id = await cook_on_the_site(scenario, site, signed_in)
    scenario.primary.queue_structured({"jobs": []})
    scenario.primary.queue_structured({"steps": []})  # CF1: step 3's links ("dry ingredients")
    scenario.primary.queue_structured({"steps": []})  # CK12: the step titles
    for action in ("next", "next"):
        await act(scenario, site, signed_in, cooking, session_id, action)
    assert scenario.inbox("Erin") == []
    await scenario.say("Erin", "next")  # typed in Telegram: the card comes to chat
    assert scenario.inbox("Erin")[-1].startswith("Pancakes: step 2 of 5")
    edited = len(scenario.edits("Erin"))
    await act(scenario, site, signed_in, cooking, session_id, "next")
    assert len(scenario.edits("Erin")) == edited + 1  # from then on it's edited in place
