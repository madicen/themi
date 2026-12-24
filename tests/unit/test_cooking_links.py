"""CK2: which ingredient lines each step uses (by rule, and by one cached model call), and the
"With grams" units. The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

import pytest

from tests.fixtures.chocolate_cake import USES, chocolate_cake
from tests.fixtures.cookbook import document, load
from tests.scenarios.harness import Scenario
from tests.unit.test_cook_screen import ALFREDO, RANCH, lines
from themi.ai.errors import PermanentError
from themi_home import cookbook as book
from themi_home import keys
from themi_home.cooking import Cooking, CookingPreferences
from themi_home.cooking_links import gaps, group_words, rule_links, whole_links, with_grams, words
from themi_home.recipe_groceries import read_line


def fixture_recipes() -> list:
    return [r for r in book.parse(document()).recipes if r.steps]


def linked(name: str) -> dict[int, list[str]]:
    recipe = next(r for r in fixture_recipes() if r.name == name)
    items = [read_line(i.text) for i in recipe.ingredients]
    return {s: [items[n].item for n in found] for s, found in rule_links(recipe, items).items()}


def test_rule_links_for_the_fixture_steps() -> None:
    assert linked("Alfredo Sauce") == {0: ["cashews", "water"], 1: ["cashews"], 2: []}
    assert linked("Pancakes")[1][:3] == [
        "white whole wheat flour",
        "all-purpose flour",
        "baking powder",
    ]  # fmt: skip  "the flours": both flours, by the word that names a food alone
    every = [item for found in linked("Pancakes").values() for item in found]
    assert "onion powder" not in every  # "powder" alone: no
    assert linked("Silken Tofu Ranch Dressing") == {0: []}


def test_every_rule_link_is_named_in_its_step() -> None:
    for recipe in fixture_recipes():
        items = [read_line(i.text) for i in recipe.ingredients]
        for s, found in rule_links(recipe, items).items():
            said = words(recipe.steps[s].text)
            loose = {w.removesuffix("e") for w in said}
            for n in found:
                group = group_words(recipe.ingredients[n].group)  # CF1: or its group is named
                assert words(items[n].item) & said or (group and group <= loose), (
                    recipe.name, s, items[n].item,
                )  # fmt: skip


def test_a_gap_is_a_step_with_amounts_and_no_link() -> None:
    ranch = next(r for r in fixture_recipes() if r.name == "Silken Tofu Ranch Dressing")
    items = [read_line(i.text) for i in ranch.ingredients]
    assert gaps(ranch, rule_links(ranch, items)) == [0]  # "Blend ingredients together"
    alfredo = next(r for r in fixture_recipes() if r.name == "Alfredo Sauce")
    items = [read_line(i.text) for i in alfredo.ingredients]
    assert gaps(alfredo, rule_links(alfredo, items)) == []  # step 3 names no amount


def test_with_grams_only_where_the_line_gives_a_weight() -> None:
    assert with_grams("1 Cup cashews, soaked in water for at least 10 minutes (130g)") == (
        "1 Cup (130 g) cashews, soaked in water for at least 10 minutes"
    )
    assert with_grams("1 ½ Cup (180 grams) white whole wheat flour") == (
        "1 ½ Cup (180 g) white whole wheat flour"
    )
    assert with_grams("1 Tbsp + 1 tsp baking powder (20g)") == "1 Tbsp + 1 tsp (20 g) baking powder"
    assert with_grams("2 tsp pure vanilla extract") == "2 tsp pure vanilla extract"  # no weight
    assert with_grams("1.5 Cups water (355mL)") == "1.5 Cups water (355mL)"  # not a weight


@pytest.fixture
def cooking(scenario: Scenario) -> Cooking:
    load(scenario.app.services)
    found = scenario.app.services.maybe(keys.cooking)
    assert found is not None
    return found


def ranch(cooking: Cooking):  # type: ignore[no-untyped-def]
    return next(r for r in cooking.recipes.all() if r.name == "Silken Tofu Ranch Dressing")


async def test_model_links_kept_and_dropped(scenario: Scenario, cooking: Cooking) -> None:
    scenario.primary.queue_structured(lines(RANCH))
    recipe = ranch(cooking)
    items = await cooking.groceries.ingredients(scenario.member("Erin"), recipe)
    scenario.primary.queue_structured(
        {
            "steps": [
                {
                    "step": 1,
                    "lines": [
                        {"line": 1, "item": "silken tofu"},
                        {"line": 4, "item": "garlic"},
                        {"line": 2, "item": "butter"},  # not in "2 Tbsp water": dropped
                        {"line": 40, "item": "salt"},  # no such line: dropped
                    ],
                },
                {"step": 9, "lines": [{"line": 1, "item": "silken tofu"}]},  # no such step
            ]
        }
    )
    await cooking.links.ensure(scenario.member("Erin"), recipe, items)
    assert cooking.links.links(recipe, items) == {0: [0, 3]}
    assert scenario.primary.requests[-1].prompt.startswith(
        '<data source="recipe Silken Tofu Ranch Dressing">'
    )  # the recipe is data


async def test_the_links_are_cached_until_the_words_change(
    scenario: Scenario, cooking: Cooking
) -> None:
    scenario.primary.queue_structured(lines(RANCH))
    recipe = ranch(cooking)
    erin = scenario.member("Erin")
    items = await cooking.groceries.ingredients(erin, recipe)
    scenario.primary.queue_structured({"steps": [{"step": 1, "lines": []}]})
    await cooking.links.ensure(erin, recipe, items)
    calls = len(scenario.primary.requests)
    await cooking.links.ensure(erin, recipe, items)
    assert len(scenario.primary.requests) == calls  # from the cache
    from dataclasses import replace

    changed = replace(recipe, steps=[replace(recipe.steps[0], text="Blend all ingredients well")])
    scenario.primary.queue_structured({"steps": [{"step": 1, "lines": []}]})
    await cooking.links.ensure(erin, changed, items)
    assert len(scenario.primary.requests) == calls + 1  # new words: asked again


async def test_no_model_means_rule_links_only(scenario: Scenario, cooking: Cooking) -> None:
    scenario.primary.queue_structured(lines(RANCH))
    recipe = ranch(cooking)
    erin = scenario.member("Erin")
    items = await cooking.groceries.ingredients(erin, recipe)
    scenario.primary.queue_error(PermanentError("no key"), op="structured")
    scenario.fallback.queue_error(PermanentError("no key"), op="structured")
    await cooking.links.ensure(erin, recipe, items)
    every = list(range(len(recipe.ingredients)))
    assert cooking.links.links(recipe, items) == {0: every}  # F83e: one step uses them all
    assert cooking.links.cached(recipe) is None  # asked again next time


async def to_steps(scenario: Scenario, cooking: Cooking, *, in_group: bool = False) -> int:
    scenario.primary.queue_structured(lines(ALFREDO))
    alfredo = next(r for r in cooking.recipes.all() if r.name == "Alfredo Sauce")
    session = await cooking.start(scenario.member("Erin"), alfredo, in_group=in_group)
    scenario.primary.queue_structured({"jobs": []})
    for action in ("next", "next"):
        await cooking.advance(session, action)
    return session.id


async def test_the_amounts_for_this_step(scenario: Scenario, cooking: Cooking) -> None:
    erin = scenario.member("Erin")
    await to_steps(scenario, cooking)
    amounts = cooking.state(erin)["amounts"]
    assert [a["line"] for a in amounts["uses"]] == [
        "1 Cup cashews, soaked in water for at least 10 minutes (130g)",
        "1.5 Cups water (355mL)",
    ]
    assert len(amounts["groups"]) == 1 and len(amounts["groups"][0]["lines"]) == 9
    scenario.app.store.save_preferences(erin, erin.id, CookingPreferences, cooking_units="grams")
    uses = cooking.state(erin)["amounts"]["uses"]
    assert uses[0]["line"] == "1 Cup (130 g) cashews, soaked in water for at least 10 minutes"


async def test_scale_mid_session(scenario: Scenario, cooking: Cooking) -> None:
    erin = scenario.member("Erin")
    session_id = await to_steps(scenario, cooking)
    state = cooking.state(erin)
    tapped = await cooking.act_from_page(erin, session_id, "scale", state["seq"], {"for": "6"})
    assert not tapped and tapped.said.startswith("Alfredo Sauce doesn't say how many it makes")
    tapped = await cooking.act_from_page(erin, session_id, "scale", state["seq"],
                                         {"said": "double"})  # fmt: skip
    assert tapped and tapped.said == "Now double the recipe."
    state = cooking.state(erin)
    assert state["amounts"]["uses"][0]["line"].startswith("2 Cups cashews")
    assert state["scale_words"] == "double"
    assert [o["on"] for o in state["scales"]["options"]] == [False, False, True]
    assert scenario.edits("Erin")[-1]["text"].startswith("Alfredo Sauce, doubled:")
    scenario.app.db.execute("UPDATE recipes SET yield_said = '4' WHERE name = 'Alfredo Sauce'")
    tapped = await cooking.act_from_page(erin, session_id, "scale", state["seq"], {"for": "6"})
    assert tapped.said == "Now for 6." and cooking.state(erin)["scales"]["for"] == 6


async def test_used_ticks_are_shared(scenario: Scenario, cooking: Cooking) -> None:
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    session_id = await to_steps(scenario, cooking, in_group=True)
    seq = cooking.state(husband)["seq"]
    assert await cooking.act_from_page(husband, session_id, "use", seq, {"n": "0"})
    assert [a["used"] for a in cooking.state(erin)["amounts"]["uses"]] == [True, False]
    drawer = cooking.state(erin)["amounts"]["groups"][0]["lines"]
    assert drawer[0]["used"] is True
    seq = cooking.state(erin)["seq"]
    assert await cooking.act_from_page(erin, session_id, "use", seq, {"n": "0"})  # a second tap
    assert cooking.state(husband)["amounts"]["uses"][0]["used"] is False


# ----- CF1: ingredient groups and collective words (the spices bug) --------------------------


def made(lines: list[tuple[str, str]], steps: list[str], recipe_id: int = 0):  # type: ignore[no-untyped-def]
    from datetime import UTC, datetime

    from themi_home.cookbook import Line
    from themi_home.recipes import Recipe

    return Recipe(
        id=recipe_id, key="k", source="doc", url=None, section="Entrees", subsection="",
        name="Chana Masala", ingredients=tuple(Line(t, g) for t, g in lines),
        steps=tuple(Line(s) for s in steps), notes=(), source_text="", kind="recipe", chart=(),
        yield_count=None, yield_said=None, needs_look="", removed=False,
        updated_at=datetime(2026, 10, 21, tzinfo=UTC),
    )  # fmt: skip


SPICES = [("1 tsp cumin", "Spices"), ("1 tsp smoked paprika", "Spices"),
          ("½ tsp chili powder", "Spices"), ("1 tsp salt", "Spices")]  # fmt: skip


def test_a_group_named_in_a_step_uses_every_line_of_it() -> None:
    steps = ["Add the onion and spices and cook 2 minutes.", "Stir in the chickpeas."]
    recipe = made([("1 onion, diced", ""), *SPICES, ("1 can chickpeas", "")], steps)
    items = [read_line(i.text) for i in recipe.ingredients]
    assert rule_links(recipe, items) == {0: [0, 1, 2, 3, 4], 1: [5]}
    paste = made([("2 cloves garlic", "Masala Paste"), ("1 inch ginger", "Masala Paste"),
                  ("1 Tbsp oil", "")], ["Heat the oil, then fry the masala paste."])  # fmt: skip
    items = [read_line(i.text) for i in paste.ingredients]
    assert rule_links(paste, items) == {0: [0, 1, 2]}
    sauce = made([("1 tsp onion powder", "For the sauce"), ("1 tsp baking powder", "")],
                 ["Whisk the baking powder in."])  # fmt: skip
    items = [read_line(i.text) for i in sauce.ingredients]
    assert rule_links(sauce, items) == {0: [1]}  # "the" isn't the sauce group's name


def test_a_collective_word_is_a_gap_though_the_rule_found_something() -> None:
    lines_ = [("1 onion, diced", ""), *[(t, "") for t, _ in SPICES]]
    recipe = made(lines_, ["Add the onion and spices.", "Add the onion.", "Add the rest."])
    items = [read_line(i.text) for i in recipe.ingredients]
    found = rule_links(recipe, items)
    assert found[0] == [0] and found[2] == []
    assert gaps(recipe, found) == [0, 2]  # "spices", "the rest"; step 2 names everything


async def test_the_models_links_are_the_steps_lines(scenario: Scenario, cooking: Cooking) -> None:
    alfredo = next(r for r in cooking.recipes.all() if r.name == "Alfredo Sauce")
    lines_ = [("1 onion, diced", ""), *[(t, "") for t, _ in SPICES]]
    recipe = made(lines_, ["Add the onion and spices.", "Add the onion."], recipe_id=alfredo.id)
    items = [read_line(i.text) for i in recipe.ingredients]
    scenario.primary.queue_structured(
        {"steps": [{"step": 1, "lines": [{"line": n, "item": items[n - 1].item}
                                         for n in (2, 3, 4, 5)]},
                   {"step": 2, "lines": [{"line": 3, "item": items[2].item}]}]}
    )  # fmt: skip
    await cooking.links.ensure(scenario.member("Erin"), recipe, items)
    # F101g: its answer stands as it is. It was joined to the rule's for a gap (CF1), and not
    # used for step 2 at all.
    assert cooking.links.links(recipe, items) == {0: [1, 2, 3, 4], 1: [2]}


# ----- F101g: the Pi's Chocolate Cake (#346, #347, #349, #354) ----------------------------


def cake(recipe_id: int = 0):  # type: ignore[no-untyped-def]
    recipe = chocolate_cake(made([], [], recipe_id))
    return recipe, [read_line(i.text) for i in recipe.ingredients]


@pytest.mark.parametrize(("bug", "step"), [(346, 0), (347, 1), (354, 3), (349, 4)])
def test_bugs_346_347_349_354_the_cakes_steps_by_the_rule(bug: int, step: int) -> None:
    recipe, items = cake()
    assert rule_links(recipe, items)[step] == USES[step], f"#{bug}"


def test_the_rule_leaves_only_the_vanilla_out() -> None:
    recipe, items = cake()
    assert rule_links(recipe, items) == {**USES, 5: [13, 14]}  # "the vanilla": the model's


async def test_bugs_346_to_354_the_cakes_steps_as_the_model_says(
    scenario: Scenario, cooking: Cooking
) -> None:
    alfredo = next(r for r in cooking.recipes.all() if r.name == "Alfredo Sauce")
    recipe, items = cake(alfredo.id)
    scenario.primary.queue_structured(
        mapped(*([(n + 1, items[n].item) for n in USES[s]] for s in range(6)))
    )
    await cooking.links.ensure(scenario.member("Erin"), recipe, items)
    assert cooking.links.links(recipe, items) == USES
    assert "16. 2 tsp vanilla extract [Katy's Frosting]" in scenario.primary.requests[-1].prompt


async def test_every_recipe_with_steps_is_asked_about_once(
    scenario: Scenario, cooking: Cooking
) -> None:
    alfredo = next(r for r in cooking.recipes.all() if r.name == "Alfredo Sauce")
    items = [read_line(i.text) for i in alfredo.ingredients]
    assert gaps(alfredo, rule_links(alfredo, items)) == []  # the rule is sure, and asked anyway
    scenario.primary.queue_structured(mapped([(1, "cashews")], [], []))
    await cooking.links.ensure(scenario.member("Erin"), alfredo, items)
    assert cooking.links.links(alfredo, items) == {0: [0], 1: [], 2: []}


async def test_bug_354_the_guessed_flour_is_taken_back(cooking: Cooking) -> None:
    import json
    from pathlib import Path

    from themi_home import cooking as module
    from themi_home.cooking_links import digest
    from themi_home.cooking_notes import add_fix

    recipe, items = stored(cooking, HAM)
    db = cooking.services.store.db
    db.execute(
        "INSERT INTO cooking_links (recipe_id, hash, data, created_at) VALUES (?, ?, ?, '2026')",
        (recipe.id, digest(recipe), json.dumps({"0": [0], "1": [1, 2], "2": []})),
    )

    def tapped(said: str, step: int, add: list[int]) -> None:
        note = db.execute(
            "INSERT INTO cooking_notes (recipe_id, member_id, chip, said, how, recipe_digest, "
            "created_at) VALUES (?, 1, 'Missing ingredients', ?, 'tap', ?, '2026-12-16')",
            (recipe.id, said, digest(recipe)),
        )
        add_fix(db, recipe, step, "links", {"add": add, "remove": []}, note)

    tapped("", 2, [2])  # a bare tap: the sorter's guess, which the links' own answer hasn't
    tapped("the miso too", 0, [1])  # they named it: it stays
    sql = Path(module.__file__).parent / "cooking_schema" / "0008_guessed_lines.sql"
    db.execute(sql.read_text())
    assert cooking.links.links(recipe, items) == {0: [0, 1], 1: [1, 2], 2: []}


# ----- F83e: the Pi's recipes (#336, #338, #340) ------------------------------------------

HAM = (
    ["15 oz Can of Cannellini Beans (or Navy)", "1 Tbsp Miso Paste", "2 cups Vital Wheat Gluten"],
    ["Open the can of beans, and do not drain the beans", "Blend everything else",
     "Knead for 3 - 5 minutes"],
)  # fmt: skip
CAKE = (
    ["2 Tbsp all purpose flour", "1 Tbsp canola oil, melted coconut oil or vegan butter",
     "3 Tbsp non-dairy milk"],
    ["Melt the butter if using.", "Add in the remainder ingredients.",
     "Microwave for 90 seconds or until done"],
)  # fmt: skip


def stored(cooking: Cooking, made: tuple[list[str], list[str]], name: str = "Pancakes"):  # type: ignore[no-untyped-def]
    """The Pi's lines and steps, in place of a cookbook recipe's."""
    import json

    db = cooking.services.store.db
    db.execute(
        "UPDATE recipes SET ingredients = ?, steps = ? WHERE name = ?",
        (*(json.dumps([{"text": t, "group": ""} for t in part]) for part in made), name),
    )
    recipe = next(r for r in cooking.recipes.all() if r.name == name)
    return recipe, [read_line(i.text) for i in recipe.ingredients]


def mapped(*steps: list[tuple[int, str]]) -> dict:
    return {"steps": [
        {"step": s, "lines": [{"line": n, "item": item} for n, item in found]}
        for s, found in enumerate(steps, start=1)
    ]}  # fmt: skip


async def test_bug_340_the_beans_are_shown(scenario: Scenario, cooking: Cooking) -> None:
    recipe, items = stored(cooking, HAM)
    assert rule_links(recipe, items)[0] == [] and 0 in gaps(recipe, rule_links(recipe, items))
    scenario.primary.queue_structured(mapped([(1, "beans")], [(2, "miso paste")], []))
    await cooking.links.ensure(scenario.member("Erin"), recipe, items)
    found = cooking.links.links(recipe, items)
    assert found[0] == [0] and found[2] == []  # kneading uses none


async def test_bug_338_only_the_butter_is_melted(scenario: Scenario, cooking: Cooking) -> None:
    recipe, items = stored(cooking, CAKE)
    scenario.primary.queue_structured(
        mapped([(2, "vegan butter")], [(1, "flour"), (3, "milk")], [])
    )
    await cooking.links.ensure(scenario.member("Erin"), recipe, items)
    assert cooking.links.links(recipe, items) == {0: [1], 1: [0, 2], 2: []}


async def test_bug_336_one_step_uses_every_line(scenario: Scenario, cooking: Cooking) -> None:
    recipe, items = stored(cooking, (CAKE[0], ["Microwave for 60 seconds or until done"]))
    calls = len(scenario.primary.requests)
    await cooking.links.ensure(scenario.member("Erin"), recipe, items)
    assert len(scenario.primary.requests) == calls  # nothing to ask
    assert cooking.links.links(recipe, items) == {0: [0, 1, 2]}


async def test_f83e_a_whole_recipe_on_one_step_is_taken_back(cooking: Cooking) -> None:
    from pathlib import Path

    from themi_home import cooking as module
    from themi_home.cooking_links import digest
    from themi_home.cooking_notes import add_fix

    recipe, items = stored(cooking, CAKE)
    db = cooking.services.store.db

    def tapped(chip: str, said: str, add: list[int]) -> None:
        note = db.execute(
            "INSERT INTO cooking_notes (recipe_id, member_id, chip, said, how, recipe_digest, "
            "created_at) VALUES (?, 1, ?, ?, 'tap', ?, '2026-12-10')",
            (recipe.id, chip, said, digest(recipe)),
        )
        add_fix(db, recipe, 0, "links", {"add": add, "remove": []}, note)

    tapped("Missing ingredients", "", [0, 1, 2])  # the Pi's recipe_fixes 2
    sql = Path(module.__file__).parent / "cooking_schema" / "0007_whole_recipe_fixes.sql"
    assert cooking.links.links(recipe, items)[0] == [0, 1, 2]
    db.execute(sql.read_text())
    assert cooking.links.links(recipe, items)[0] == []
    tapped("Missing ingredients", "", [1])
    db.execute(sql.read_text())
    assert cooking.links.links(recipe, items)[0] == [1]  # one line: a real fix


# ----- F111d (bug #364): "Combine all ingredients" -------------------------------------------

CRESCENTS = (
    ["1 Cup ground walnuts or pecans", "1 Cup butter", "3/4 Cup sugar", "2.5 Cups sifted flour",
     "1.5 tsp. vanilla extract"],
    ["Combine all ingredients. Knead to a smooth dough and roll into balls or form into crescents. "
     "Bake on an ungreased cookie sheet at 350\u2070F for 10 to 15 minutes. While still warm, "
     "roll in powdered sugar."],
)  # fmt: skip


async def test_bug_364_all_ingredients_is_every_line(scenario: Scenario, cooking: Cooking) -> None:
    recipe, items = stored(cooking, CRESCENTS)
    assert rule_links(recipe, items) == {0: [2]}  # "powdered sugar": what it showed
    calls = len(scenario.primary.requests)
    await cooking.links.ensure(scenario.member("Erin"), recipe, items)
    assert len(scenario.primary.requests) == calls  # nothing to ask
    assert cooking.links.links(recipe, items) == {0: [0, 1, 2, 3, 4]}


def whole(lines_: list[str], *steps: str) -> dict[int, list[int]]:
    recipe = made([(t, "") for t in lines_], list(steps))
    return whole_links(recipe, [read_line(t) for t in lines_])


@pytest.mark.parametrize(
    ("step", "uses"),
    [("Blend ingredients together until smooth (2-3 minutes for the rice).", [0, 1, 2, 3]),
     ("Combine all of the ingredients in the bag provided.", [0, 1, 2, 3]),
     ("Mix everything in a pot, heat until bubbling.", [0, 1, 2, 3]),
     ("Add all the ingredients except the oil to a tall glass jar.", [0, 1, 3]),
     ("Puree all the ingredients, except the starch and oil, until smooth.", [0, 3]),
     ("Add all ingredients except the oil. Drizzle in the olive oil slowly.", [0, 1, 2, 3])],
)  # fmt: skip
def test_the_ways_it_is_said(step: str, uses: list[int]) -> None:
    assert whole(
        ["1 Cup rice", "2 Tbsp tapioca starch", "3 Tbsp olive oil", "1 tsp salt"], step
    ) == {0: uses}


def test_the_rest_and_the_others_are_still_the_models() -> None:
    lines_ = ["1 Cup rice", "1 tsp salt"]
    for step in ("Whisk other ingredients until dissolved.", "Add the remaining ingredients.",
                 "Mix everything else in."):  # fmt: skip
        assert whole(lines_, step) == {}


def test_a_step_takes_only_its_own_parts_lines() -> None:
    from dataclasses import replace

    from themi_home.cookbook import Line

    recipe = made([("1 Cup flour", "For the Cake"), ("1 Cup cream", "For the Frosting"),
                   ("1 tsp salt", "For the Frosting")], ["Whip all ingredients."])  # fmt: skip
    items = [read_line(i.text) for i in recipe.ingredients]
    assert whole_links(recipe, items) == {}  # which part, it doesn't say
    recipe = replace(recipe, steps=(Line("Whip all ingredients.", "Frosting"),))
    assert whole_links(recipe, items) == {0: [1, 2]}


def test_one_step_with_an_exception_is_asked_about() -> None:
    recipe = made([("1 Cup broth", ""), ("8 oz noodles", "")],
                  ["Add all ingredients except the noodles. Boil the noodles apart."])  # fmt: skip
    items = [read_line(i.text) for i in recipe.ingredients]
    assert gaps(recipe, rule_links(recipe, items)) == [0]
