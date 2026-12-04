# ruff: noqa: RUF001  (recipes write a quarter with a fraction slash: bug #318)
"""GW4: weights nobody could find online become small weighing tasks: only for recipes the
family cooked or keeps in the cookbook, one per ingredient, at most 3 open. What they weigh
goes in the guide and closes the task. The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

import httpx
import pytest

from tests.fixtures.cookbook import load
from tests.fixtures.weights_guide import WEIGHTS_GUIDE
from tests.scenarios.harness import Scenario
from themi.core import keys
from themi_home.gram_weights import GramWeights, key


@pytest.fixture
def weights(scenario: Scenario) -> GramWeights:
    guides = scenario.app.services.maybe(keys.guides)
    assert guides is not None
    guides.save(scenario.member("Erin"), "Weights of Common Ingredients", WEIGHTS_GUIDE,
                personal=False)  # fmt: skip
    found = scenario.app.services.maybe(GramWeights)
    assert found is not None
    return found


def tasks(scenario: Scenario) -> list[dict]:
    return scenario.app.db.query("SELECT * FROM tasks ORDER BY id")


def web_recipe(scenario: Scenario, name: str, lines: list[str]) -> int:
    import json

    return scenario.app.db.execute(
        "INSERT INTO recipes (key, source, url, name, ingredients, created_at, updated_at) "
        "VALUES (?, 'web', 'https://cooks.example/x', ?, ?, '2026-10-21', '2026-10-21')",
        (f"web:{name}", name, json.dumps([{"text": t, "group": ""} for t in lines])),
    )


async def test_a_cookbook_recipes_missing_weight_becomes_a_task(
    scenario: Scenario, weights: GramWeights
) -> None:
    load(scenario.app.services)
    weights.record("unsweetened almond milk", "wanted")  # the pancakes': nobody found it
    await weights.look_up()
    made = [t for t in tasks(scenario) if "almond milk" in t["title"]]
    assert len(made) == 1
    task = made[0]
    assert task["title"] == "Weigh 1 cup of unsweetened almond milk when you're next cooking"
    assert (task["kind"], task["effort"], task["importance"], task["due_on"]) == (
        "physical",
        1,
        "low",
        None,
    )
    assert "Weigh it on the kitchen scale" in task["steps"]
    meta = weights.meta(key("almond milk"))
    assert meta is not None and meta["task_id"] == task["id"]
    await weights.look_up()
    assert len([t for t in tasks(scenario) if "almond milk" in t["title"]]) == 1  # one only


async def test_browsing_a_web_recipe_makes_no_chores(
    scenario: Scenario, weights: GramWeights
) -> None:
    web_recipe(scenario, "Teff Pancakes", ["1 cup teff flour"])
    weights.record("teff flour", "wanted")
    await weights.look_up()
    assert tasks(scenario) == []


async def test_a_cooked_web_recipe_does(scenario: Scenario, weights: GramWeights) -> None:
    recipe_id = web_recipe(scenario, "Teff Pancakes", ["1 cup teff flour"])
    erin = scenario.member("Erin")
    scenario.app.db.execute(
        "INSERT INTO cooking_sessions (member_id, recipe_id, phase, started_at, last_tap_at) "
        "VALUES (?, ?, 'done', '2026-10-20', '2026-10-20')",
        (erin.id, recipe_id),
    )
    weights.record("teff flour", "wanted")
    await weights.look_up()
    assert [t["title"] for t in tasks(scenario)] == [
        "Weigh 1 cup of teff flour when you're next cooking"
    ]


async def test_at_most_three_open(scenario: Scenario, weights: GramWeights) -> None:
    web_recipe(scenario, "Flours", [f"1 cup {n} flour" for n in ("teff", "rye", "oat", "spelt")])
    scenario.app.db.execute("UPDATE recipes SET source = 'doc'")  # kept in the cookbook
    for name in ("teff flour", "rye flour", "oat flour", "spelt flour"):
        weights.record(name, "wanted")
    await weights.look_up()
    assert len(tasks(scenario)) == 3
    first = tasks(scenario)[0]
    board = scenario.app.services.get(keys.taskboard)
    await board.complete(first["id"], scenario.member("Erin"))  # done without saying grams
    await weights.look_up()
    assert len(tasks(scenario)) == 4  # a slot opened


async def test_a_reply_saves_the_weight_and_closes_the_task(
    scenario: Scenario, weights: GramWeights
) -> None:
    web_recipe(scenario, "Teff Pancakes", ["1 cup teff flour"])
    scenario.app.db.execute("UPDATE recipes SET source = 'doc'")
    weights.record("teff flour", "wanted")
    await weights.look_up()
    (task,) = tasks(scenario)
    scenario.primary.queue_tool_call(
        "weighed_gram_weight",
        {"ingredient": "teff flour", "amount": 1, "unit": "cup", "grams": 92},
    )
    replies = await scenario.say("Erin", "A cup of teff flour was 92 grams")
    assert replies == [
        "Saved: 1 Cup Teff Flour: Weight in Grams 92g. Teff Pancakes now shows grams for it."
        " And 'Weigh 1 cup of teff flour when you're next cooking' is done."  # F65a
    ]
    assert weights.book().grams("teff flour", 1, "cup") == 92
    meta = weights.meta(key("teff flour"))
    assert meta is not None and meta["source"] == "weighed" and meta["task_id"] is None
    assert scenario.app.db.scalar("SELECT status FROM tasks WHERE id = ?", (task["id"],)) == "done"


async def test_a_weight_that_cant_be_right_is_asked_about(
    scenario: Scenario, weights: GramWeights
) -> None:
    scenario.primary.queue_tool_call(
        "weighed_gram_weight",
        {"ingredient": "teff flour", "amount": 1, "unit": "cup", "grams": 920},
    )
    scenario.primary.queue_text("920 g for a cup seems a lot. Could you check the scale?")
    await scenario.say("Erin", "A cup of teff flour was 920 grams")
    assert not weights.book().has("teff flour")


async def test_a_weight_filled_another_way_cancels_its_task(
    scenario: Scenario, weights: GramWeights
) -> None:
    web_recipe(scenario, "Teff Pancakes", ["1 cup teff flour"])
    scenario.app.db.execute("UPDATE recipes SET source = 'doc'")
    weights.record("teff flour", "wanted")
    await weights.look_up()
    (task,) = tasks(scenario)
    guide = weights.guide()
    guides = scenario.app.services.maybe(keys.guides)
    assert guide is not None and guides is not None
    guides.append_line(guide.id, "1 cup teff flour = 92 g")  # typed on the Guides page
    await weights.look_up()
    status = scenario.app.db.scalar("SELECT status FROM tasks WHERE id = ?", (task["id"],))
    assert status == "cancelled"
    assert weights.meta(key("teff flour")) is None  # the family's own line now


async def test_a_lookup_that_fills_it_cancels_its_task(
    scenario: Scenario, weights: GramWeights
) -> None:
    web_recipe(scenario, "Teff Pancakes", ["1 cup teff flour"])
    scenario.app.db.execute("UPDATE recipes SET source = 'doc'")
    weights.record("teff flour", "wanted")
    await weights.look_up()
    (task,) = tasks(scenario)
    assert await weights.save(scenario.member("Erin"), "teff flour", 1, "cup", 92, "web",
                              agrees=2)  # fmt: skip
    status = scenario.app.db.scalar("SELECT status FROM tasks WHERE id = ?", (task["id"],))
    assert status == "cancelled"


# ----- F44b (bug #210): weigh a Tbsp of a spice, not a cup ------------------------------


def cookbook_recipe(scenario: Scenario, name: str, lines: list[str]) -> int:
    recipe_id = web_recipe(scenario, name, lines)
    scenario.app.db.execute("UPDATE recipes SET source = 'doc' WHERE id = ?", (recipe_id,))
    return recipe_id


def titles(scenario: Scenario) -> list[str]:
    return [t["title"] for t in tasks(scenario) if t["status"] == "open"]


async def test_bug_210_a_spice_used_by_the_teaspoon_is_weighed_by_the_tablespoon(
    scenario: Scenario, weights: GramWeights
) -> None:
    cookbook_recipe(scenario, "Pumpkin Pie", ["½ tsp ground nutmeg", "1 cup sugar"])
    cookbook_recipe(scenario, "Alfredo Sauce", ["¼ tsp ground nutmeg"])
    cookbook_recipe(scenario, "Bechamel Sauce", ["Pinch of ground nutmeg"])
    weights.record("ground nutmeg", "wanted")
    await weights.look_up()
    assert titles(scenario) == ["Weigh 1 tablespoon of ground nutmeg when you're next cooking"]
    (task,) = tasks(scenario)
    assert "Spoon ground nutmeg into a 1 tablespoon measure and level it off" in task["steps"]


async def test_cups_or_a_big_volume_still_weigh_a_cup(
    scenario: Scenario, weights: GramWeights
) -> None:
    cookbook_recipe(scenario, "Bread", ["1 tsp teff flour", "2 cups teff flour"])
    cookbook_recipe(scenario, "Soup", ["250 ml oat cream"])
    cookbook_recipe(scenario, "Dressing", ["15 ml rice vinegar"])
    for name in ("teff flour", "oat cream", "rice vinegar"):
        weights.record(name, "wanted")
    await weights.look_up()
    assert sorted(titles(scenario)) == [
        "Weigh 1 cup of oat cream when you're next cooking",
        "Weigh 1 cup of teff flour when you're next cooking",
        "Weigh 1 tablespoon of rice vinegar when you're next cooking",
    ]


async def test_one_of_a_counted_thing_is_singular(scenario: Scenario, weights: GramWeights) -> None:
    cookbook_recipe(scenario, "Alfredo Sauce", ["2 garlic cloves, peeled and left whole"])
    weights.record("garlic cloves", "wanted")
    await weights.look_up()
    assert titles(scenario) == ["Weigh one garlic clove"]


def test_one_of() -> None:
    from themi_home.gram_weights import one_of

    for plural, single in [("garlic cloves", "garlic clove"), ("large eggs", "large egg"),
                           ("bay leaves", "bay leaf"), ("cherry tomatoes", "cherry tomato"),
                           ("strawberries", "strawberry"), ("hummus", "hummus"),
                           ("onion", "onion"), ("molasses", "molasses")]:  # fmt: skip
        assert one_of(plural) == single


async def test_an_open_cup_task_becomes_the_tablespoon_one_once(
    scenario: Scenario, weights: GramWeights
) -> None:
    """The Pi's task 111, made before the fix: renamed in place, no new task."""
    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    cookbook_recipe(scenario, "Pumpkin Pie", ["½ tsp ground nutmeg"])
    erin = scenario.member("Erin")
    steps = [
        "Spoon ground nutmeg into a 1 cup measure and level it off",
        "Weigh it on the kitchen scale",
        "Tell me the grams",
    ]
    title = "Weigh 1 cup of ground nutmeg when you're next cooking"
    old = await board.create(erin, title, "physical", 1, importance="low", steps=steps)
    weights.record("ground nutmeg", "wanted")
    scenario.app.db.execute(
        "UPDATE gram_weights_meta SET task_id = ? WHERE key = ?", (old.id, key("ground nutmeg"))
    )
    await weights.look_up()
    await weights.look_up()
    assert [(t["id"], t["title"]) for t in tasks(scenario)] == [
        (old.id, "Weigh 1 tablespoon of ground nutmeg when you're next cooking")
    ]


async def test_a_tablespoon_weighed_is_saved_as_a_tablespoon(
    scenario: Scenario, weights: GramWeights
) -> None:
    cookbook_recipe(scenario, "Pumpkin Pie", ["½ tsp ground nutmeg"])
    weights.record("ground nutmeg", "wanted")
    await weights.look_up()
    scenario.primary.queue_tool_call(
        "weighed_gram_weight",
        {"ingredient": "ground nutmeg", "amount": 1, "unit": "tbsp", "grams": 7},
    )
    scenario.primary.queue_text("Saved.")
    await scenario.say("Erin", "The tablespoon of nutmeg was 7 g")
    assert weights.book().grams("ground nutmeg", 1, "tbsp") == 7
    assert titles(scenario) == []


def cooked(scenario: Scenario, recipe_id: int, name: str, when: str = "2026-10-20") -> None:
    scenario.app.db.execute(
        "INSERT INTO cooking_sessions (member_id, recipe_id, phase, started_at, last_tap_at) "
        "VALUES (?, ?, 'done', ?, ?)",
        (scenario.member(name).id, recipe_id, when, when),
    )


def owner(scenario: Scenario, task_id: int) -> tuple[int | None, int]:
    row = scenario.app.db.one("SELECT assignee, shared FROM tasks WHERE id = ?", (task_id,))
    assert row is not None
    return row["assignee"], row["shared"]


async def test_reply_491_the_weighing_task_is_the_cooks(
    scenario: Scenario, weights: GramWeights
) -> None:
    """F45d (reply 491): Michael cooked, and the tasks were all Erin's (the first admin's)."""
    bread = cookbook_recipe(scenario, "No-Time Bread", ["¾ tsp balsamic vinegar"])
    cooked(scenario, bread, "Erin", "2026-10-10")
    cooked(scenario, bread, "Husband", "2026-10-20")  # the latest cook
    weights.record("balsamic vinegar", "wanted")
    await weights.look_up()
    (task,) = tasks(scenario)
    assert owner(scenario, task["id"]) == (scenario.member("Husband").id, 0)


async def test_a_recipe_nobody_cooked_is_either_of_yours(
    scenario: Scenario, weights: GramWeights
) -> None:
    cookbook_recipe(scenario, "Pumpkin Pie", ["½ tsp ground nutmeg"])
    weights.record("ground nutmeg", "wanted")
    await weights.look_up()
    (task,) = tasks(scenario)
    assert owner(scenario, task["id"])[1] == 1  # shared: on both lists


async def test_a_saved_recipe_is_whoever_saved_its(
    scenario: Scenario, weights: GramWeights
) -> None:
    import json

    pie = cookbook_recipe(scenario, "Pumpkin Pie", ["½ tsp ground nutmeg"])
    scenario.app.db.execute(
        "INSERT INTO pending_actions (category, member_id, summary, executor, payload, status, "
        "created_at, updated_at) VALUES ('cookbook_add', ?, 'Add', 'cookbook.add', ?, 'done', "
        "'2026-10-20', '2026-10-20')",
        (scenario.member("Husband").id, json.dumps({"recipe": pie, "section": "Desserts"})),
    )
    weights.record("ground nutmeg", "wanted")
    await weights.look_up()
    (task,) = tasks(scenario)
    assert owner(scenario, task["id"]) == (scenario.member("Husband").id, 0)


async def test_erins_open_task_moves_to_the_cook_once_quietly(
    scenario: Scenario, weights: GramWeights
) -> None:
    pie = cookbook_recipe(scenario, "Pumpkin Pie", ["½ tsp ground nutmeg"])
    weights.record("ground nutmeg", "wanted")
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    board = scenario.app.services.get(keys.taskboard)
    made = await board.create(erin, "Weigh 1 tablespoon of ground nutmeg when you're next "
                              "cooking", "physical", 1, assignee=erin, nudge=False)  # fmt: skip
    scenario.app.db.execute(
        "UPDATE gram_weights_meta SET task_id = ? WHERE key = 'ground nutmeg'", (made.id,)
    )
    cooked(scenario, pie, "Husband")
    sent = len(scenario.inbox("Husband")) + len(scenario.inbox("Erin"))
    await weights.look_up()
    assert owner(scenario, made.id) == (husband.id, 0)
    assert len(scenario.inbox("Husband")) + len(scenario.inbox("Erin")) == sent  # no message
    await board.reassign(made.id, erin)  # Erin takes it back
    await weights.look_up()
    assert owner(scenario, made.id) == (erin.id, 0)  # moved once, not again


async def test_nutmeg_told_for_a_ground_nutmeg_task_asks(
    scenario: Scenario, weights: GramWeights
) -> None:
    """F45d (reply 491): "1 tbsp of nutmeg is about 7g" saved "nutmeg"; task 111 was for
    "ground nutmeg" and stayed open."""
    cookbook_recipe(scenario, "Pumpkin Pie", ["½ tsp ground nutmeg"])
    weights.record("ground nutmeg", "wanted")
    await weights.look_up()
    (task,) = tasks(scenario)
    scenario.primary.queue_tool_call(
        "weighed_gram_weight", {"ingredient": "nutmeg", "amount": 1, "unit": "tbsp", "grams": 7}
    )
    (reply,) = await scenario.say("Husband", "1 tbsp of nutmeg is about 7g")
    assert reply.startswith("Saved: 1 Tbsp Nutmeg: Weight in Grams 7g.")
    assert reply.endswith("Is that the ground nutmeg for your weighing task too?")
    assert scenario.last_buttons("Husband") == ["Yes, the same", "No"]
    await scenario.tap("Husband", "Yes, the same")
    assert scenario.app.db.scalar("SELECT status FROM tasks WHERE id = ?", (task["id"],)) == "done"
    assert weights.book().grams("ground nutmeg", 1, "tbsp") == 7
    assert (
        weights.meta(key("ground nutmeg")) is None
        or (weights.meta(key("ground nutmeg")) or {}).get("source") != "wanted"
    )


async def test_no_leaves_the_task_open(scenario: Scenario, weights: GramWeights) -> None:
    cookbook_recipe(scenario, "Pumpkin Pie", ["½ tsp ground nutmeg"])
    weights.record("ground nutmeg", "wanted")
    await weights.look_up()
    (task,) = tasks(scenario)
    scenario.primary.queue_tool_call(
        "weighed_gram_weight", {"ingredient": "nutmeg", "amount": 1, "unit": "tbsp", "grams": 7}
    )
    await scenario.say("Husband", "1 tbsp of nutmeg is about 7g")
    await scenario.tap("Husband", "No")
    assert scenario.app.db.scalar("SELECT status FROM tasks WHERE id = ?", (task["id"],)) == "open"
    assert not weights.book().has("ground nutmeg")


async def test_a_weighing_task_says_so_in_the_open_items(
    scenario: Scenario, weights: GramWeights
) -> None:
    pie = cookbook_recipe(scenario, "Pumpkin Pie", ["½ tsp ground nutmeg"])
    cooked(scenario, pie, "Husband")
    weights.record("ground nutmeg", "wanted")
    await weights.look_up()
    scenario.primary.queue_tool_call("list_open_items", {})
    scenario.primary.queue_text("ok")
    await scenario.say("Husband", "What's open?")
    from themi.ai.types import ToolResult

    result = [
        b.content
        for m in scenario.primary.last_request.messages
        for b in m.content
        if isinstance(b, ToolResult)
    ][-1]
    assert (
        "Weigh 1 tablespoon of ground nutmeg when you're next cooking. A weighing task, for "
        "ground nutmeg in the weights guide." in result
    )


async def test_bug_282_a_cup_of_dill_is_nine_grams(
    scenario: Scenario, weights: GramWeights
) -> None:
    """F65a: "1 cup of fresh dill sprigs weighs about 9 grams" was refused as no weight."""
    cookbook_recipe(scenario, "Tzatziki", ["1 cup fresh herbs- dill"])
    weights.record("fresh herbs- dill", "wanted")
    await weights.look_up()
    (task,) = tasks(scenario)
    scenario.primary.queue_tool_call(
        "weighed_gram_weight",
        {"ingredient": "fresh dill sprigs", "amount": 1, "unit": "cup", "grams": 9},
    )
    (reply,) = await scenario.say("Husband", "1 cup of fresh dill sprigs weighs about 9 grams")
    assert reply.startswith("Saved: 1 Cup Fresh Dill Sprigs: Weight in Grams 9g.")
    assert reply.endswith(f"And '{task['title']}' is done.")
    assert scenario.app.db.scalar("SELECT status FROM tasks WHERE id = ?", (task["id"],)) == "done"


async def test_bug_282_onion_powder_closes_the_rounded_tsp_task(
    scenario: Scenario, weights: GramWeights
) -> None:
    """F65a: "One rounded teaspoon of onion powder is three grams" left "Weigh one rounded
    tsp onion powder" open: its key has the measure words in it."""
    cookbook_recipe(scenario, "Gravy", ["1 rounded tsp onion powder"])
    weights.record("rounded tsp onion powder", "wanted")
    await weights.look_up()
    (task,) = tasks(scenario)
    scenario.primary.queue_tool_call(
        "weighed_gram_weight",
        {"ingredient": "onion powder", "amount": 1, "unit": "tsp", "grams": 3},
    )
    (reply,) = await scenario.say("Husband", "One rounded teaspoon of onion powder is 3 grams")
    assert reply.endswith(f"And '{task['title']}' is done.")
    assert "Is that the" not in reply
    assert scenario.app.db.scalar("SELECT status FROM tasks WHERE id = ?", (task["id"],)) == "done"


async def test_two_tasks_for_one_ingredient_close_neither_by_measure(
    scenario: Scenario, weights: GramWeights
) -> None:
    cookbook_recipe(scenario, "Gravy", ["1 rounded tsp onion powder", "1 heaped tsp onion powder"])
    weights.record("rounded tsp onion powder", "wanted")
    weights.record("heaped tsp onion powder", "wanted")
    await weights.look_up()
    assert weights.task_for_measure("onion powder") is None


# ----- F75a (bug #318): weighing tasks made from a recipe line's typo -------------------

ROYAL_ICING = [
    "1 Cupconfectioners' sugar",
    "2 tsp non-dairy milk substitute (like rice milk, or water)",
    "1⁄4 tsp almond extract (or clear vanilla)",
]


async def test_bug_318_tasks_made_from_a_typo_are_cancelled_quietly(
    scenario: Scenario, weights: GramWeights
) -> None:
    guides = scenario.app.services.maybe(keys.guides)
    guide = weights.guide()
    assert guides is not None and guide is not None
    for line in ("1 Cup Powdered Sugar: Weight in Grams 120g",
                 "1 tsp Almond Extract: Weight in Grams 4g"):  # fmt: skip
        guides.append_line(guide.id, line)
    cookbook_recipe(scenario, "Royal Icing", ROYAL_ICING)
    board = scenario.app.services.get(keys.taskboard)
    erin = scenario.member("Erin")
    for name in ("Cupconfectioners' sugar", "⁄4 tsp almond extract"):  # as the Pi read them
        weights.record(name, "wanted")
        task = await board.create(
            erin, f"Weigh one {name}", "physical", 1, importance="low", nudge=False
        )
        scenario.app.db.execute(
            "UPDATE gram_weights_meta SET task_id = ? WHERE key = ?", (task.id, key(name))
        )
    weights.record("non-dairy milk substitute", "wanted")
    weights.record("C sugar", "wanted")  # "⅓ C sugar" as the Pi read it: never a task now
    before = len(scenario.inbox("Erin"))
    await weights.look_up()
    statuses = {t["title"]: t["status"] for t in tasks(scenario)}
    assert statuses["Weigh one Cupconfectioners' sugar"] == "cancelled"
    assert statuses["Weigh one ⁄4 tsp almond extract"] == "cancelled"
    for name in ("Cupconfectioners' sugar", "⁄4 tsp almond extract"):
        assert weights.meta(key(name)) is None
    assert titles(scenario) == [  # F75b's job
        "Weigh 1 tablespoon of non-dairy milk substitute when you're next cooking"
    ]
    said = scenario.inbox("Erin")[before:]  # only the new task's nudge
    assert not [m for m in said if "sugar" in m or "almond" in m]
    await weights.look_up()
    assert len(titles(scenario)) == 1  # they don't come back


async def test_reply_691_a_weight_for_each_is_saved(
    scenario: Scenario, weights: GramWeights
) -> None:
    """F75a: 'each' was refused four times, and the model said 'Saved' anyway."""
    scenario.primary.queue_tool_call(
        "weighed_gram_weight",
        {"ingredient": "4 x 8 inch sheet of dried kombu", "unit": "each", "amount": 1,
         "grams": 18},
    )  # fmt: skip
    replies = await scenario.say("Erin", "A 4×8 inch piece of dried kombu weighs 18 grams")
    assert replies and replies[0].startswith("Saved:")
    assert weights.book().grams("4 x 8 inch sheet of dried kombu", 1, "each") == 18


# ----- F75b (bug #318): before a weighing task, is it a weight the guide already has? -------


def same_checks(scenario: Scenario) -> list:
    from themi_home.gram_weights import SAME_SYSTEM

    return [
        r for p in (scenario.primary, scenario.fallback) for r in p.requests
        if r.op == "structured" and r.system == SAME_SYSTEM
    ]  # fmt: skip


def answer(scenario: Scenario, *answers: dict) -> None:
    names = [{"same_as": "", "read_as": "", "why": "", **a} for a in answers]
    scenario.primary.queue_structured({"names": names})


def add_lines(weights: GramWeights, scenario: Scenario, *lines: str) -> None:
    guides = scenario.app.services.maybe(keys.guides)
    guide = weights.guide()
    assert guides is not None and guide is not None
    for line in lines:
        guides.append_line(guide.id, line)


async def old_task(scenario: Scenario, weights: GramWeights, name: str) -> int:
    """A weighing task made before F75b, as on the Pi (188)."""
    board = scenario.app.services.get(keys.taskboard)
    weights.record(name, "wanted")
    task = await board.create(scenario.member("Erin"), f"Weigh {name}", "physical", 1,
                              importance="low", nudge=False)  # fmt: skip
    scenario.app.db.execute(
        "UPDATE gram_weights_meta SET task_id = ? WHERE key = ?", (task.id, key(name))
    )
    return task.id


async def test_bug_318_non_dairy_milk_substitute_is_the_guides_non_dairy_milk(
    scenario: Scenario, weights: GramWeights
) -> None:
    add_lines(weights, scenario, "1 Cup Non Dairy Milk: Weight in Grams 240g",
              "1 Tbsp Milk Powder: Weight in Grams 8g",
              "1 Cup Powdered Sugar: Weight in Grams 120g",
              "1 tsp Almond Extract: Weight in Grams 4g")  # fmt: skip
    cookbook_recipe(scenario, "Royal Icing", ROYAL_ICING)
    task_id = await old_task(scenario, weights, "non-dairy milk substitute")
    before = len(scenario.inbox("Erin"))
    answer(scenario, {"number": 1, "same_as": "non dairy milk", "why": "the same milk"})
    await weights.look_up()
    status = scenario.app.db.scalar("SELECT status FROM tasks WHERE id = ?", (task_id,))
    assert status == "cancelled"
    assert weights.meta(key("non-dairy milk substitute")) is None
    alias = scenario.app.db.one("SELECT * FROM gram_aliases WHERE alias = ?",
                                (key("non-dairy milk substitute"),))  # fmt: skip
    assert alias is not None and (alias["source"], alias["key"], alias["member_id"]) == (
        "model", key("non dairy milk"), None)  # fmt: skip
    assert weights.book().grams("non-dairy milk substitute", 1, "cup") == 240
    assert scenario.inbox("Erin")[before:] == []  # quietly
    (asked,) = same_checks(scenario)
    assert '<data source="ingredient 1">\nnon-dairy milk substitute\n' in asked.prompt
    assert "- 2 tsp non-dairy milk substitute (like rice milk, or water) (in Royal Icing)" in (
        asked.prompt
    )
    assert '<data source="guide names">' in asked.prompt and "Milk Powder" in asked.prompt
    guide = weights.guide()
    assert guide is not None
    notes = weights.notes(guide)
    assert notes is not None
    assert ("1 Cup Non Dairy Milk: Weight in Grams 240g",
            "Themi also uses it for non-dairy milk substitute") in notes.notes  # fmt: skip
    await weights.look_up()
    assert titles(scenario) == []  # all three of Royal Icing's lines weigh now


async def test_a_name_not_in_the_guide_is_ignored_and_asked_about_once(
    scenario: Scenario, weights: GramWeights
) -> None:
    cookbook_recipe(scenario, "Teff Pancakes", ["1 cup teff flour"])
    weights.record("teff flour", "wanted")
    answer(scenario, {"number": 1, "same_as": "Plant Milk"})  # not one of the guide's
    await weights.look_up()
    assert titles(scenario) == ["Weigh 1 cup of teff flour when you're next cooking"]
    meta = weights.meta(key("teff flour"))
    assert meta is not None and meta["checked_at"]
    await scenario.advance(minutes=20)
    await weights.look_up()
    assert len(same_checks(scenario)) == 1


async def test_a_typo_read_as_a_guide_name_is_that_one(
    scenario: Scenario, weights: GramWeights
) -> None:
    add_lines(weights, scenario, "1 tsp Almond Extract: Weight in Grams 4g")
    cookbook_recipe(scenario, "Kransekake", ["1 tsp almond extrct"])
    weights.record("almond extrct", "wanted")
    answer(scenario, {"number": 1, "read_as": "almond extract"})
    await weights.look_up()
    assert titles(scenario) == []
    assert weights.book().grams("almond extrct", 1, "tsp") == 4


async def test_a_typo_read_as_a_new_name_names_the_task_and_weighing_it_closes_it(
    scenario: Scenario, weights: GramWeights
) -> None:
    cookbook_recipe(scenario, "Royal Icing", ["1 Cupconfectioners' sugar"])
    weights.record("Cupconfectioners' sugar", "wanted")
    answer(scenario, {"number": 1, "read_as": "confectioners' sugar"})
    await weights.look_up()
    assert titles(scenario) == ["Weigh one confectioners' sugar"]
    scenario.primary.queue_tool_call(
        "weighed_gram_weight",
        {"ingredient": "confectioners' sugar", "amount": 1, "unit": "cup", "grams": 120},
    )
    replies = await scenario.say("Erin", "a cup of confectioners' sugar is 120 g")
    assert "And 'Weigh one confectioners' sugar' is done." in replies[0]
    assert titles(scenario) == []


async def test_a_busy_model_makes_the_task_wait_for_the_next_run(
    scenario: Scenario, weights: GramWeights
) -> None:
    from themi.ai.errors import MalformedOutputError

    cookbook_recipe(scenario, "Teff Pancakes", ["1 cup teff flour"])
    weights.record("teff flour", "wanted")
    scenario.primary.queue_error(MalformedOutputError("not JSON"), op="structured")
    scenario.fallback.queue_error(MalformedOutputError("not JSON"), op="structured")
    await weights.look_up()
    assert titles(scenario) == []
    await weights.look_up()  # nothing else changed: it asks again
    assert titles(scenario) == ["Weigh 1 cup of teff flour when you're next cooking"]
    assert len(same_checks(scenario)) == 3  # primary and fallback, then the default


async def test_no_model_makes_the_task_as_before(scenario: Scenario, weights: GramWeights) -> None:
    from themi.ai.errors import PermanentError

    cookbook_recipe(scenario, "Teff Pancakes", ["1 cup teff flour"])
    weights.record("teff flour", "wanted")
    scenario.primary.queue_error(PermanentError("no key"), op="structured")
    scenario.fallback.queue_error(PermanentError("no key"), op="structured")
    await weights.look_up()
    assert titles(scenario) == ["Weigh 1 cup of teff flour when you're next cooking"]


# ----- F76c (bug #319): the tasks just marked done are known, and said ---------------------


async def tea_bag_tasks(scenario: Scenario, weights: GramWeights) -> list[dict]:
    web_recipe(scenario, "Teas", ["1 licorice tea bag", "1 echinacea tea bag"])
    scenario.app.db.execute("UPDATE recipes SET source = 'doc'")
    for name in ("licorice tea bag", "echinacea tea bag"):
        weights.record(name, "wanted")
    await weights.look_up()
    made = [t for t in tasks(scenario) if "tea bag" in t["title"]]
    assert len(made) == 2
    return made


async def test_bug_319_the_tasks_a_weight_closed_are_said_and_known_after(
    scenario: Scenario, weights: GramWeights
) -> None:
    licorice, echinacea = await tea_bag_tasks(scenario, weights)
    board = scenario.app.services.get(keys.taskboard)
    erin = scenario.member("Erin")
    vacuum = await board.create(erin, "Unjam the vacuum", "physical", 1)
    scenario.primary.queue_tool_calls([  # reply 693's calls, word for word
        ("weighed_gram_weight", {"amount": 1, "unit": "each", "grams": 2,
                                 "ingredient": "licorice tea bag"}, None),
        ("weighed_gram_weight", {"unit": "each", "grams": 2, "amount": 1,
                                 "ingredient": "echinacea tea bag"}, None),
        ("complete_task", {"task_id": licorice["id"]}, None),
        ("complete_task", {"task_id": echinacea["id"]}, None),
    ])  # fmt: skip
    (said,) = await scenario.say("Erin", "Both tea bags weigh 2g")
    assert f"And '{licorice['title']}' is done." in said
    assert f"And '{echinacea['title']}' is done." in said
    assert said.count("Saved:") == 2
    # 694: "Did you mark the related tasks as done?" went to the vacuum
    scenario.primary.queue_tool_call("complete_task", {"task_id": vacuum.id})
    scenario.primary.queue_text("")
    replies = await scenario.say("Erin", "Did you mark the related tasks as done?")
    assert (
        replies[-1] == (f'"{echinacea["title"]}" and "{licorice["title"]}" are done already.')
        or replies[-1] == f'"{licorice["title"]}" and "{echinacea["title"]}" are done already.'
    )
    assert board.get(vacuum.id).status == "open"
    # 695: what the model sees lists them as done
    items = [i.summary for i in board.open_items(erin)]
    lately = next(i for i in items if i.startswith("Done lately"))
    assert licorice["title"] in lately and echinacea["title"] in lately


async def test_bug_319_done_lately_is_the_last_day_only(
    scenario: Scenario, weights: GramWeights
) -> None:
    board = scenario.app.services.get(keys.taskboard)
    erin = scenario.member("Erin")
    old = await board.create(erin, "Sharpen knives", "physical", 1)
    await board.complete(old.id, erin)
    await scenario.advance(hours=30)
    new = await board.create(erin, "Refill the feeder", "physical", 1)
    await board.complete(new.id, erin)
    (lately,) = [i.summary for i in board.open_items(erin) if i.summary.startswith("Done lately")]
    assert "Refill the feeder" in lately and "Sharpen knives" not in lately


# ----- F76d (idea #320): is it worth weighing? ------------------------------------------------


async def pi_tasks_196_to_198(scenario: Scenario, weights: GramWeights) -> dict[str, int]:
    """The Pi's open weighing tasks on 4 Dec, each checked by F75b already."""
    cookbook_recipe(scenario, "Miso Soup", ["1 cup vegetable broth", "1 onion", "1 clove"])
    made = {name: await old_task(scenario, weights, name)
            for name in ("vegetable broth", "onion", "clove")}  # fmt: skip
    scenario.app.db.execute("UPDATE gram_weights_meta SET checked_at = '2026-10-20'")
    return made


async def test_idea_320_broth_onion_and_clove_arent_weighed(
    scenario: Scenario, weights: GramWeights
) -> None:
    made = await pi_tasks_196_to_198(scenario, weights)
    before = len(scenario.inbox("Erin"))
    answer(  # in key order: "broth vegetable", "clove", "onion"
        scenario, {"number": 1, "weigh": "water"}, {"number": 2, "weigh": "tiny"},
        {"number": 3, "weigh": "counted"},
    )  # fmt: skip
    await weights.look_up()
    assert titles(scenario) == []
    statuses = {n: scenario.app.db.scalar("SELECT status FROM tasks WHERE id = ?", (i,))
                for n, i in made.items()}  # fmt: skip
    assert statuses == dict.fromkeys(made, "cancelled")
    assert weights.book().grams("vegetable broth", 1, "cup") == 240
    assert weights.shown("1 cup vegetable broth", "grams") != "1 cup vegetable broth"
    assert (weights.meta(key("onion")) or {})["skip"] == "counted"
    assert (weights.meta(key("clove")) or {})["skip"] == "tiny"
    assert scenario.inbox("Erin")[before:] == []  # nothing sent to anyone
    guide = weights.guide()
    assert guide is not None
    notes = weights.notes(guide)
    assert notes is not None
    assert ("1 Cup Vegetable Broth: Weight in Grams 240g", "about, as water") in notes.notes
    assert [(n, why) for n, why, _, _ in notes.left_out] == [
        ("clove", "too little to matter"), ("onion", "used whole"),
    ]  # fmt: skip
    await scenario.advance(minutes=20)
    await weights.look_up()
    assert len(same_checks(scenario)) == 1  # asked once
    assert titles(scenario) == []


async def test_idea_320_weighing_after_all(
    scenario: Scenario, weights: GramWeights, site: httpx.AsyncClient
) -> None:
    from tests.fixtures.web import sign_in

    await pi_tasks_196_to_198(scenario, weights)
    answer(scenario, {"number": 1, "weigh": "yes"}, {"number": 2, "weigh": "tiny"},
           {"number": 3, "weigh": "counted"})  # fmt: skip
    await weights.look_up()
    assert titles(scenario) == ["Weigh 1 cup of vegetable broth when you're next cooking"]
    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get("/guides")).text
    assert "Weigh it after all" in page and "used whole" in page
    response = await site.post("/guides/weights/weigh", data={"csrf": csrf, "key": key("onion")})
    assert response.status_code == 303
    await scenario.advance(minutes=20)
    await weights.look_up()
    assert "Weigh one onion" in titles(scenario)
    # a weight told for a skipped one saves it, and it's weighed from then on
    scenario.primary.queue_tool_call(
        "weighed_gram_weight", {"ingredient": "clove", "amount": 1, "unit": "each", "grams": 3}
    )
    await scenario.say("Erin", "A clove is 3 g")
    assert (weights.meta(key("clove")) or {})["skip"] is None
    assert weights.book().grams("clove", 1, "each") == 3


async def test_idea_320_a_new_name_is_asked_about_weighing_with_the_same_check(
    scenario: Scenario, weights: GramWeights
) -> None:
    cookbook_recipe(scenario, "Tea", ["1 licorice tea bag"])
    weights.record("licorice tea bag", "wanted")
    answer(scenario, {"number": 1, "weigh": "counted"})
    await weights.look_up()
    assert titles(scenario) == []
    (asked,) = same_checks(scenario)
    assert "'counted' for something used whole" in asked.system
    assert (weights.meta(key("licorice tea bag")) or {})["skip"] == "counted"
