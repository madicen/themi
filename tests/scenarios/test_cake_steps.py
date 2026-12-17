"""F101h (bugs #348 and #353): the Pi's Chocolate Cake on the cook screen: five steps, the
baking with both its timers, and the cookbook's note under the step before it. The clock starts
Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from typing import Any

import httpx

from tests.fixtures.chocolate_cake import CHOCOLATE
from tests.fixtures.cookbook import load
from tests.fixtures.web import sign_in
from tests.scenarios.harness import Scenario
from tests.unit.test_cook_screen import lines
from themi_home import keys
from themi_home.cookbook_edit import Op, edit_paras, read_entry
from themi_home.cooking import Cooking, step_parts
from themi_home.cooking_notes import add_fix, live_fixes
from themi_home.cooking_screen import state as cook_state
from themi_home.recipes import Recipe

NOTE = "Note: Batter will be loose and thin but this is 100% supposed to be this way."


def blocks(*, note: bool = True) -> list[Any]:
    """The cake as the doc has it; without its note, as Themi read it before: a plain line."""
    out: list[Any] = [("H1", "Desserts"), ("H4", "Chocolate Cake"), ("H5", "Ingredients")]
    for part, heading in ((CHOCOLATE[0], None), (CHOCOLATE[1], "Instructions")):
        out += [("H5", heading)] if heading else []
        group = ""
        for text, named in part:
            if named != group:
                out.append(("H6", named))
                group = named
            out.append(("P", text if note else text.replace("*Note: ", "")))
    return [*out, ("P", "-----")]


def cake(cooking: Cooking) -> Recipe:
    return next(r for r in cooking.recipes.all() if r.name == "Chocolate Cake")


async def test_bugs_348_and_353_the_cake_is_five_steps(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    cooking = scenario.app.services.maybe(keys.cooking)
    assert cooking is not None
    load(scenario.app.services, blocks(note=False))  # as it was: six steps
    before = cake(cooking)
    assert len(before.steps) == 6
    add_fix(scenario.app.db, before, 4, "timer", {"said": "", "minutes": 4}, None)
    add_fix(scenario.app.db, before, 2, "timer", {"said": "", "minutes": 9}, None)  # the note's
    load(scenario.app.services, blocks())
    recipe = cake(cooking)
    assert [s.note for s in recipe.steps] == ["", NOTE, "", "", ""]
    assert live_fixes(scenario.app.db, recipe, "timer") == {3: [{"said": "", "minutes": 4}]}

    erin = scenario.member("Erin")
    scenario.primary.queue_structured(lines([i.text for i in recipe.ingredients]))
    session = await cooking.start(erin, recipe)
    scenario.primary.queue_structured({"jobs": []})
    for action in ("next", "next", "goto:2"):
        await cooking.advance(session, action)
    state = cook_state(cooking, erin)
    assert state["step"]["words"] == "Step 2 of 5" and state["step"]["note"] == NOTE
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/session/cook/view")).text
    assert f'<p class="cook-step-note">{NOTE}</p>' in page
    assert NOTE in (await site.get(f"/recipes/{recipe.id}")).text

    await cooking.advance(session, "goto:3")
    state = cook_state(cooking, erin)
    assert state["step"]["text"].startswith("evenly split up") and "note" not in state["step"]
    assert [o["label"] for o in state["offers"]] == [
        "Timer 33 min (33-37, check at 30)",
        "Timer 15 min",
    ]
    assert state["more_offers"] == []


async def test_past_three_the_rest_are_under_more_timers(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    cooking = scenario.app.services.maybe(keys.cooking)
    assert cooking is not None
    fry = "Fry 2 minutes, flip, fry 3 minutes, rest 5 minutes, then bake 20 minutes."
    load(scenario.app.services, [("H4", "Cutlets"), ("H5", "Ingredients"), ("P", "2 cutlets"),
                                 ("H5", "Instructions"), ("P", fry), ("P", "Serve."),
                                 ("P", "-----")])  # fmt: skip
    recipe = next(r for r in cooking.recipes.all() if r.name == "Cutlets")
    for minutes in (20, 7):  # one the step offers by now, one it doesn't
        add_fix(scenario.app.db, recipe, 0, "timer", {"said": "", "minutes": minutes}, None)
    erin = scenario.member("Erin")
    scenario.primary.queue_structured(lines([i.text for i in recipe.ingredients]))
    session = await cooking.start(erin, recipe)
    scenario.primary.queue_structured({"jobs": []})
    for action in ("next", "next", "goto:1"):
        await cooking.advance(session, action)
    state = cook_state(cooking, erin)
    assert [o["minutes"] for o in state["offers"]] == [2, 3, 5]
    assert [o["minutes"] for o in state["more_offers"]] == [20, 7]
    await sign_in(scenario, site, "Erin")
    assert "<summary>More timers</summary>" in (await site.get("/session/cook/view")).text


async def test_a_long_steps_note_is_under_its_last_part(scenario: Scenario) -> None:
    long = " ".join(["Stir the pot and keep the heat low while it thickens."] * 12)
    load(scenario.app.services, [("H4", "Stew"), ("H5", "Ingredients"), ("P", "2 potatoes"),
                                 ("H5", "Instructions"), ("P", long), ("P", "*Note: Slow is good."),
                                 ("P", "Serve."), ("P", "-----")])  # fmt: skip
    cooking = scenario.app.services.maybe(keys.cooking)
    assert cooking is not None
    stew = next(r for r in cooking.recipes.all() if r.name == "Stew")
    assert [(p.label, p.note) for p in step_parts(stew)] == [
        ("1a", ""), ("1b", "Note: Slow is good."), ("2", ""),
    ]  # fmt: skip


def test_a_change_after_a_noted_step_goes_past_its_note() -> None:
    from tests.fixtures.cookbook import document

    entry = read_entry(document(blocks()), "h.0001", "Chocolate Cake")
    assert entry is not None
    steps = [p.body for p in entry.paras if p.role == "step"]
    assert len(steps) == 5 and [p.body for p in entry.paras if p.role == "note"] == [NOTE]
    paras = edit_paras(entry, [Op("insert_step", new=("Grease the pans.",), after=steps[1])])
    at = next(n for n, p in enumerate(paras) if p.body == "Grease the pans.")
    assert paras[at - 1].body == NOTE
