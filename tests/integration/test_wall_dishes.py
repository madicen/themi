"""WL9b: the small lists at the foot of the wall are cards with a count and an Open link, and
Things to cook opens a view of its dishes, numbered, each unfolding in place to its
ingredients and Start cooking. The scenario's day is Wednesday 21 October 2026, 9 am,
Los Angeles."""

from __future__ import annotations

import re

from tests.integration.test_wall_card import foot, kicker
from tests.integration.test_wall_list_views import get, post, soup
from tests.integration.test_wall_screen import screen, wall, words
from tests.scenarios.harness import Scenario
from themi.core import keys

__all__ = ["wall"]  # the fixture


def smalls(page: str) -> str:
    return page[page.index('id="wall-smalls"') : page.index('id="wall-stale"')]


def cards(page: str) -> list[str]:
    """F69b: each list's card is a <section> (its head and rows are buttons); Choose lists
    (F69a) is a button of its own, left out."""
    return re.findall(
        r'<section[^>]*class="wall-card wall-small[^"]*".*?</section>', smalls(page), re.S
    )


def numbered(view: str) -> list[str]:
    return [
        f"{n} {name}"
        for n, name in re.findall(
            r'<span class="dish-num">(\d+)</span>'
            r'<span class="wall-words"><span class="wall-title">([^<]+)</span>',
            view,
        )
    ]


# ----- the cards ----------------------------------------------------------------------


async def test_groceries_and_things_to_cook_are_cards_with_a_count(wall: Scenario) -> None:
    # F69b changed the card: a head that opens the list, with how many are left, and the
    # items as rows (Things to cook's each open their dish), where WL9b had one button.
    item = soup(wall)
    wall.app.services.get(keys.groceries).add(["grapes"], by=wall.member("Erin"))
    groceries, cook = cards(await screen(wall))
    assert 'hx-get="/wall/view/list/groceries"' in groceries
    assert words(groceries) == "Groceries 1 Grapes"
    assert 'hx-get="/wall/view/dishes"' in cook
    assert words(cook) == "Things to cook 2 Bean soup Creami prep"
    assert f'hx-get="/wall/view/dish/{item}"' in cook  # F69b: a dish's row opens it


async def test_nothing_on_groceries_says_so(wall: Scenario) -> None:
    [groceries] = cards(await screen(wall))
    assert words(groceries) == "Groceries Nothing needed"  # F69b: no count, no Open words


async def test_another_household_list_is_a_card_with_its_count_that_opens_it(
    wall: Scenario,
) -> None:
    # F59e (idea #254) changed this: the card opens its List view (it had no link in WL9b).
    lists = wall.app.services.get(keys.lists)
    erin = wall.member("Erin")
    store = lists.create(erin, "Hardware store", personal=False)
    lists.add(store, ["Hinges", "Glue", "Sandpaper", "Bulbs", "Screws"], erin)
    _, hardware = cards(await screen(wall))
    assert words(hardware) == "Hardware store 5 Hinges Glue Sandpaper Bulbs Screws"  # F69b
    assert f'hx-get="/wall/view/list/list/{store.id}"' in hardware


# ----- the Things to cook view ----------------------------------------------------------


async def test_open_ideas_lists_the_dishes_numbered(wall: Scenario) -> None:
    item = soup(wall)
    view = (await get(wall, "/wall/view/dishes")).text
    assert kicker(view) == "Household"
    assert numbered(view) == ["01 Bean soup", "02 Creami prep"]
    assert foot(view) == ["2 ideas saved"]
    assert f'hx-get="/wall/view/dish/{item}"' in view
    assert 'name="have"' not in view  # nothing unfolded yet


async def test_a_dish_unfolds_in_place_and_folds_again(wall: Scenario) -> None:
    item = soup(wall)
    view = (await get(wall, f"/wall/view/dish/{item}")).text
    assert numbered(view) == ["01 Bean soup", "02 Creami prep"]  # still the whole list
    names = re.findall(r'name="have" value="([^"]+)"', view)
    assert names == ["white beans", "broth", "onion"]
    assert "Husband is cooking" in view and "Erin is cooking" in view
    opened = view[view.index('class="sheet-row sheet-dish open"') :]
    assert opened.index('hx-get="/wall/view/dishes"') < opened.index('name="have"')


async def test_a_dish_without_a_recipe_unfolds_to_say_so(wall: Scenario) -> None:
    soup(wall)
    lists = wall.app.services.get(keys.lists)
    [nl] = [n for n in lists.visible(wall.member("Erin")) if n.name == "Things to cook"]
    creami = next(i for i in nl.open_items if i.name == "Creami prep")
    view = (await get(wall, f"/wall/view/dish/{creami.id}")).text
    assert "no recipe for this" in view and "is cooking" not in view
    assert numbered(view) == ["01 Bean soup", "02 Creami prep"]


async def test_add_the_rest_stays_on_that_dish(wall: Scenario) -> None:
    item = soup(wall)
    view = (await post(wall, f"/wall/view/dish/{item}/add", have=["onion", "broth"])).text
    row = wall.app.db.one("SELECT payload FROM pending_actions WHERE category = 'grocery_list_add'")
    assert row is not None and '"items": ["white beans"]' in row["payload"]
    assert 'class="sheet-row sheet-dish open"' in view and 'name="have"' in view
    assert 'role="status"' in view


# ----- F64g (idea #271): editing Things to cook on the wall ----------------------------


def dishes_now(wall: Scenario) -> list[str]:
    lists = wall.app.services.get(keys.lists)
    [nl] = [n for n in lists.visible(wall.member("Erin")) if n.name == "Things to cook"]
    return [i.name for i in nl.open_items]


async def test_a_dish_is_added_and_renamed_on_the_wall(wall: Scenario) -> None:
    soup(wall)
    view = (await get(wall, "/wall/view/dishes")).text
    assert 'placeholder="Add a dish"' in view
    added = (await post(wall, "/wall/view/dishes", op="add", text="Lentil stew")).text
    assert dishes_now(wall) == ["Bean soup", "Creami prep", "Lentil stew"]
    assert numbered(added)[-1] == "03 Lentil stew" and "Added Lentil stew" in added
    stew = (await get(wall, "/wall/view/dishes")).text
    item = re.findall(r'hx-get="/wall/view/dish/(\d+)"', stew)[-1]
    opened = (await get(wall, f"/wall/view/dish/{item}")).text
    assert ">Rename</button>" in opened and ">Made it</button>" in opened
    renamed = await post(wall, "/wall/view/dishes", op="rename", id=item, text="Red lentil stew")
    assert dishes_now(wall)[-1] == "Red lentil stew"
    assert 'class="sheet-row sheet-dish open"' in renamed.text  # still unfolded


async def test_made_it_and_remove_each_have_an_undo(wall: Scenario) -> None:
    item = soup(wall)
    made = (await post(wall, "/wall/view/dishes", op="made", id=str(item))).text
    assert dishes_now(wall) == ["Creami prep"]
    assert (
        "Bean soup ticked off." in made and 'data-undo-for="8"' in made and ">Undo</button>" in made
    )
    await post(wall, "/wall/view/dishes", op="undo_made", id=str(item))
    assert dishes_now(wall) == ["Bean soup", "Creami prep"]

    lists = wall.app.services.get(keys.lists)
    [nl] = [n for n in lists.visible(wall.member("Erin")) if n.name == "Things to cook"]
    creami = next(i for i in nl.open_items if i.name == "Creami prep")
    gone = (await post(wall, "/wall/view/dishes", op="remove", id=str(creami.id))).text
    assert dishes_now(wall) == ["Bean soup"] and "Creami prep taken off." in gone
    assert wall.app.db.scalar("SELECT COUNT(*) FROM list_items WHERE id = ?", (creami.id,)) == 0
    await post(wall, "/wall/view/dishes", op="undo_remove", text="Creami prep")
    assert dishes_now(wall) == ["Bean soup", "Creami prep"]


async def test_nonsense_changes_nothing(wall: Scenario) -> None:
    soup(wall)
    await post(wall, "/wall/view/dishes", op="rename", id="99999", text="Pie")
    await post(wall, "/wall/view/dishes", op="remove", id="nope")
    await post(wall, "/wall/view/dishes", op="add", text="   ")
    assert dishes_now(wall) == ["Bean soup", "Creami prep"]


async def test_start_cooking_with_three_on_the_go_says_so(wall: Scenario) -> None:
    """F64e: a fourth recipe isn't started; the wall says what's on the go."""
    item = soup(wall)
    cooking = wall.app.services.get(keys.cooking)
    recipe = next(r for r in cooking.recipes.all() if r.name == "Bean Soup")
    erin = wall.member("Erin")
    for _ in range(3):
        wall.primary.queue_structured({"lines": []})
        await cooking.start(erin, recipe)
    view = (await post(wall, f"/wall/view/dish/{item}/cook", by=str(erin.id))).text
    assert "Erin has 3 recipes on the go already" in view
    assert len(cooking.open_sessions(erin)) == 3
