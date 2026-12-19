"""F17b, Erin's idea #68: "if an item could be added to more than one list, provide a prompt
with buttons for the most likely options plus 'not now'"."""

from __future__ import annotations

from datetime import timedelta

import pytest

from tests.scenarios.harness import Scenario
from tests.scenarios.test_things_to_buy import groceries, on_it
from themi import clock

ASK = {"item": "paper towels", "lists": ["Things to Buy", "grocery list"]}


async def ask(scenario: Scenario) -> list[str]:
    scenario.primary.queue_tool_call("ask_which_list", ASK)
    return await scenario.say("Erin", "paper towels")


async def test_paper_towels_asks_which_list(scenario: Scenario) -> None:
    # #68: "paper towels" was staged for the grocery list; she meant Things to Buy.
    assert await ask(scenario) == ["Paper towels: which list?"]  # F103g: nothing's done yet
    assert scenario.last_buttons("Erin") == ["Things to Buy", "Grocery list", "Not now"]
    await scenario.tap("Erin", "Things to Buy")
    assert on_it(scenario) == [("paper towels", False)]  # the tap was her answer: on at once
    assert groceries(scenario) == []
    assert scenario.edits("Erin")[-1]["text"] == "Added paper towels to Things to Buy."


async def test_the_grocery_list_from_the_card(scenario: Scenario) -> None:
    await ask(scenario)
    await scenario.tap("Erin", "Grocery list")
    assert scenario.edits("Erin")[-1]["text"] == "Added paper towels to the grocery list."
    assert groceries(scenario) == ["paper towels"]


async def test_not_now_adds_nothing(scenario: Scenario) -> None:
    await ask(scenario)
    await scenario.tap("Erin", "Not now")
    assert scenario.edits("Erin")[-1]["text"] == "Paper towels: left off the lists for now."
    assert on_it(scenario) == [] and groceries(scenario) == []


async def test_one_list_isnt_a_question(scenario: Scenario) -> None:
    scenario.primary.queue_tool_call(
        "ask_which_list", {"item": "eggs", "lists": ["groceries", "grocery list"]}
    )
    scenario.primary.queue_text("Added.")
    await scenario.say("Erin", "eggs")
    assert "only one list" in str(scenario.primary.last_request.messages[-1])
    assert not any(t.endswith("which list?") for t in scenario.inbox("Erin"))


# ----- F103g (Erin's bug #356): answered in words ----------------------------------------------


@pytest.mark.parametrize("words", ["Things to buy", "the first one", "things to buy please."])
async def test_the_lists_name_said_back_is_the_tap(scenario: Scenario, words: str) -> None:
    await ask(scenario)
    asked = len(scenario.primary.requests)
    await scenario.say("Erin", words)
    assert len(scenario.primary.requests) == asked  # no model call: it read the list back
    assert on_it(scenario) == [("paper towels", False)]
    assert scenario.edits("Erin")[-1]["text"] == "Added paper towels to Things to Buy."


async def test_groceries_is_the_grocery_list(scenario: Scenario) -> None:
    await ask(scenario)
    await scenario.say("Erin", "groceries")
    assert groceries(scenario) == ["paper towels"]


async def test_not_now_in_words(scenario: Scenario) -> None:
    await ask(scenario)
    await scenario.say("Erin", "not now")
    assert scenario.edits("Erin")[-1]["text"] == "Paper towels: left off the lists for now."


async def test_anything_else_and_an_old_card_go_to_the_model(scenario: Scenario) -> None:
    await ask(scenario)
    scenario.primary.queue_text("It's sunny.")
    assert await scenario.say("Erin", "what's on things to buy today?") == ["It's sunny."]
    assert on_it(scenario) == []
    await scenario.tap("Erin", "Not now")
    await ask(scenario)
    clock.advance(timedelta(minutes=11))
    scenario.primary.queue_text("It's empty.")
    assert await scenario.say("Erin", "things to buy") == ["It's empty."]
    assert on_it(scenario) == []
