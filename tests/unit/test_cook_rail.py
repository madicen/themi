"""CK17: the cook screen's rail: what comes first, Gather, Prep and every step, any of which
can be jumped to and gone back to without losing what was ticked, used or timed. The clock
starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from typing import Any

import pytest

from tests.fixtures.cookbook import load, recipe
from tests.scenarios.harness import Scenario
from tests.unit.test_cook_screen import lines
from themi_home import keys
from themi_home.cooking import PHASE_LINES, Cooking, Session

LONG = (
    "Stir in the pasta and the broccoli, then cover the pot and leave it on a low heat. "
    "Cook for twenty minutes, stirring now and then so that nothing catches on the bottom. "
    "Turn the heat off when the pasta is tender, and season it with the salt and the pepper. "
    "Let it stand with the lid on for five minutes, then stir it through once more, and taste "
    "it for salt before you serve it at the table with the rest of the broccoli on top."
)
BAKE = recipe(
    "Pasta Bake",
    ["1 lb pasta", "2 Cups broccoli, chopped", "1 tsp salt"],
    ["Chop the broccoli.", LONG, "Preheat the oven to 400°F and bake for 20 minutes."],
)
PLAIN = recipe("Porridge", ["1 Cup oats", "2 Cups water"], ["Mix the oats in.", "Simmer it."])
JOBS = {
    "jobs": [{"text": "broccoli: chop", "line": 2, "tool": "knife"}],
    "titles": ["Chop the broccoli", "Cook the pasta", "Bake it"],
}


@pytest.fixture
def cooking(scenario: Scenario) -> Cooking:
    load(scenario.app.services, [*BAKE, *PLAIN])
    found = scenario.app.services.maybe(keys.cooking)
    assert found is not None
    return found


async def start(scenario: Scenario, cooking: Cooking, name: str = "Pasta Bake") -> Session:
    (found,) = [r for r in cooking.recipes.all() if r.name == name]
    scenario.primary.queue_structured(lines([i.text for i in found.ingredients]))
    return await cooking.start(scenario.member("Erin"), found)


def shown(scenario: Scenario, cooking: Cooking) -> dict[str, Any]:
    return cooking.state(scenario.member("Erin"))


def pills(state: dict[str, Any]) -> str:
    """ "Preheat* Gather Prep ...": the one they're on starred, what's behind it ticked."""
    return " | ".join(
        f"{p['title']}{'*' if p['current'] else '✓' if p['done'] else ''}" for p in state["rail"]
    )


async def tap(scenario: Scenario, cooking: Cooking, action: str, **form: str) -> Any:
    state = shown(scenario, cooking)
    return await cooking.act_from_page(
        scenario.member("Erin"), state["id"], action, state["seq"], form
    )


async def test_the_rail_in_every_phase(scenario: Scenario, cooking: Cooking) -> None:
    await start(scenario, cooking)
    ready = shown(scenario, cooking)
    assert pills(ready) == (
        "Preheat* | Gather | Prep | Chop the broccoli | Stir | Preheat the oven"
    )  # the steps' first words until the titles come with the prep
    assert ready["next_title"] == "Gather"
    assert [b["label"] for b in ready["buttons"]] == ["Next"]  # the first pill: no Back
    assert ready["buttons"][0]["words"] == "Next: Gather"
    await tap(scenario, cooking, "next")
    gather = shown(scenario, cooking)
    assert pills(gather).startswith("Preheat✓ | Gather* | Prep |")
    assert gather["buttons"][-1]["words"] == "Next: Prep"
    scenario.primary.queue_structured(JOBS)
    await tap(scenario, cooking, "next")
    prep = shown(scenario, cooking)
    assert prep["phase"] == "prep" and prep["buttons"][-1]["words"] == "Next: Chop the broccoli"
    await tap(scenario, cooking, "next")
    await tap(scenario, cooking, "next")
    split = shown(scenario, cooking)
    assert split["step"]["label"] == "2a" and split["next_title"] == "step 2b"
    assert pills(split) == (
        "Preheat✓ | Gather✓ | Prep✓ | Chop the broccoli✓ | Cook the pasta* | Bake it"
    )
    assert [p["n"] for p in split["rail"]] == [0, 0, 0, 1, 2, 3]
    halves = split["every_step"][1]["parts"]
    assert [(p["label"], p["current"]) for p in halves] == [("2a", True), ("2b", False)]
    assert " ".join(p["text"] for p in halves) == LONG
    await tap(scenario, cooking, "goto", to="3")
    last = shown(scenario, cooking)
    assert last["next_title"] == "" and last["buttons"][-1]["label"] == "All done"
    await tap(scenario, cooking, "finish")
    assert shown(scenario, cooking).get("rail", []) == []


async def test_nothing_first_and_nothing_to_prep(scenario: Scenario, cooking: Cooking) -> None:
    await start(scenario, cooking, "Porridge")
    gather = shown(scenario, cooking)
    assert pills(gather) == "Gather* | Prep | Mix the oats | Simmer"
    assert [b["label"] for b in gather["buttons"]] == ["Next"]
    assert not await tap(scenario, cooking, "back")  # nowhere to go
    assert not await cooking.on_text(_typed(scenario, "back"), scenario.member("Erin"), "back")
    scenario.primary.queue_structured({"jobs": []})
    tapped = await tap(scenario, cooking, "stage", to="prep")
    assert tapped.said == "Nothing to prep for this one."
    still = shown(scenario, cooking)
    assert pills(still) == "Gather* | Mix the oats | Simmer"  # it's known now
    assert still["buttons"][-1]["words"] == "Next: Mix the oats"
    await tap(scenario, cooking, "next")
    assert shown(scenario, cooking)["step"]["label"] == "1"
    await tap(scenario, cooking, "back")  # no Prep: to Gather
    assert shown(scenario, cooking)["phase"] == "gather"


def _typed(scenario: Scenario, text: str) -> Any:
    from themi import clock
    from themi.channels.events import InboundEvent

    return InboundEvent("text", scenario.member("Erin"), 0, None, clock.now(), 0, text=text)


async def test_jumps_keep_what_was_done_and_read_the_prep_once(
    scenario: Scenario, cooking: Cooking
) -> None:
    session = await start(scenario, cooking)
    asked = len(scenario.primary.requests)
    await tap(scenario, cooking, "stage", to="gather")
    await tap(scenario, cooking, "tick", list="gather", n="1")
    await tap(scenario, cooking, "goto", to="3")  # past Prep: nobody opened it
    assert len(scenario.primary.requests) == asked
    assert shown(scenario, cooking)["step"]["label"] == "3"
    await tap(scenario, cooking, "use", n="0")
    await tap(scenario, cooking, "timer", minutes="20", step="3")
    scenario.primary.queue_structured(JOBS)
    await tap(scenario, cooking, "stage", to="prep")
    assert len(scenario.primary.requests) == asked + 1
    await tap(scenario, cooking, "tick", list="prep", n="0")
    await tap(scenario, cooking, "back")
    gather = shown(scenario, cooking)
    assert [g["ticked"] for g in gather["gather"]] == [False, True, False]
    await tap(scenario, cooking, "next")
    assert shown(scenario, cooking)["prep"][0]["done"] is True  # as they left it
    await tap(scenario, cooking, "goto", to="1")
    await tap(scenario, cooking, "back")
    assert shown(scenario, cooking)["phase"] == "prep"
    assert len(scenario.primary.requests) == asked + 1  # worked out once
    kept = cooking.get(session.id)
    assert kept is not None and kept.used == [0]
    assert len(shown(scenario, cooking)["timers"]) == 1


async def test_back_from_every_pill(scenario: Scenario, cooking: Cooking) -> None:
    await start(scenario, cooking)
    scenario.primary.queue_structured(JOBS)
    for _ in range(3):
        await tap(scenario, cooking, "next")
    await tap(scenario, cooking, "goto", to="3")
    been = []
    while await tap(scenario, cooking, "back"):
        state = shown(scenario, cooking)
        been.append(state["step"]["label"] if state["step"] else state["phase"])
    assert been == ["2b", "2a", "1", "prep", "gather", "ready"]


async def test_next_leaves_what_comes_first_to_be_offered_again(
    scenario: Scenario, cooking: Cooking
) -> None:
    await start(scenario, cooking)
    await tap(scenario, cooking, "next")
    assert shown(scenario, cooking)["strip"]["key"] == "preheat:3"
    await tap(scenario, cooking, "back")
    assert shown(scenario, cooking)["ahead"][0]["done"] is False
    await tap(scenario, cooking, "tick", list="ahead", n="0")
    await tap(scenario, cooking, "next")
    assert shown(scenario, cooking)["strip"] is None  # ticked: it's on


@pytest.mark.parametrize("said", ["done", "Done.", "next", "skip"])
async def test_only_a_typed_done_means_it_is_done(
    scenario: Scenario, cooking: Cooking, said: str
) -> None:
    await start(scenario, cooking)
    await scenario.say("Erin", said)
    state = shown(scenario, cooking)
    assert state["phase"] == "gather"
    assert (state["strip"] is None) == said.lower().startswith("done")


async def test_a_stages_line_is_said_the_first_time_going_forward(
    scenario: Scenario, cooking: Cooking
) -> None:
    session = await start(scenario, cooking)
    await tap(scenario, cooking, "next")
    assert shown(scenario, cooking)["line"] == PHASE_LINES["gather"]
    await tap(scenario, cooking, "goto", to="2")
    assert shown(scenario, cooking)["line"] == PHASE_LINES["cook"]
    await cooking.say(session, "Nice and steady.")
    scenario.primary.queue_structured(JOBS)
    for action, to in (("stage", "prep"), ("stage", "ready"), ("next", ""), ("goto", "1")):
        await tap(scenario, cooking, action, to=to)
        assert shown(scenario, cooking)["line"] == "Nice and steady."


async def test_a_jump_from_an_older_screen_moves_nothing(
    scenario: Scenario, cooking: Cooking
) -> None:
    session = await start(scenario, cooking)
    erin, old = scenario.member("Erin"), shown(scenario, cooking)["seq"]
    await tap(scenario, cooking, "next")
    assert not await cooking.act_from_page(erin, session.id, "goto", old, {"to": "3"})
    for nowhere in ("9", "", "ready"):
        await tap(scenario, cooking, "goto", to=nowhere)
    await tap(scenario, cooking, "stage", to="cook")  # not a stage: a step is
    assert shown(scenario, cooking)["phase"] == "gather"
