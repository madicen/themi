"""F80g (Michael, 5 Dec, the Mimi food exchange of 4 Dec): "Move it to a task and make it Mimi,
not Meow Meow" changes the item just added; it never adds a second one. The scenario starts
Wednesday 21 October 2026, 9 am, Los Angeles."""

from __future__ import annotations

from datetime import timedelta

from tests.scenarios.harness import Scenario
from tests.scenarios.test_travel import tool_result
from themi import clock
from themi.core import keys
from themi.standard.lists import NamedList

FIRST = "We need to buy more Meow Meow food."
SECOND = "Move it to a task and make it Mimi, not Meow Meow"


def things_to_buy(s: Scenario) -> NamedList:
    lists = s.app.services.get(keys.lists)
    return lists.reload(lists.things_to_buy(s.member("Husband")))


def open_items(s: Scenario) -> list[str]:
    return [i.name for i in things_to_buy(s).open_items]


def offered(s: Scenario) -> set[str]:
    return {spec.name for spec in s.primary.last_request.tools}


def buy(name: str) -> dict:
    return {"items": [{"name": name, "store": "", "someday": False}]}


async def meow_meow(s: Scenario) -> None:
    """The 4 Dec first line: Meow Meow food goes on Things to Buy."""
    s.primary.queue_tool_call("add_to_things_to_buy", buy("Meow Meow food"))
    s.primary.queue_text("Added.")
    await s.say("Husband", "Add Meow Meow food to things to buy")
    assert open_items(s) == ["Meow Meow food"]


def titles(s: Scenario) -> list[str]:
    board = s.app.services.get(keys.taskboard)
    return [t.title for t in board.open_for(s.member("Husband"))]


async def test_the_exchange_is_one_reply_and_one_task(scenario: Scenario) -> None:
    """The scenario: after the second line, Things to Buy has neither item, and Michael has
    the task "Buy Mimi food"."""
    await meow_meow(scenario)
    scenario.primary.queue_tool_call(
        "change_list_item",
        {"list": "Things to Buy", "item": "Meow Meow food", "rename": "Mimi food",
         "to_task": True},
    )  # fmt: skip
    scenario.primary.queue_text("Moved it.")
    await scenario.say("Husband", SECOND)
    assert "change_list_item" in offered(scenario)  # the lists group came with the add
    assert open_items(scenario) == []
    assert "Buy Mimi food" in titles(scenario)
    assert "Moved Mimi food (was Meow Meow food) off Things to Buy" in tool_result(scenario)


async def test_adding_the_correction_again_is_refused(scenario: Scenario) -> None:
    """Reply 702: "Mimi food" went on beside "Meow Meow food"."""
    await meow_meow(scenario)
    scenario.primary.queue_tool_call("add_to_things_to_buy", buy("Mimi food"))
    scenario.primary.queue_text("Which?")
    await scenario.say("Husband", SECOND)
    result = tool_result(scenario)
    assert "That changes Meow Meow food on Things to Buy, added just now" in result
    assert "change_list_item" in result
    assert open_items(scenario) == ["Meow Meow food"]


async def test_one_more_thing_or_later_still_adds(scenario: Scenario) -> None:
    await meow_meow(scenario)
    scenario.primary.queue_tool_call("add_to_things_to_buy", buy("Mimi food"))
    scenario.primary.queue_text("Added.")
    await scenario.say("Husband", "Add Mimi food to things to buy too")
    assert open_items(scenario) == ["Meow Meow food", "Mimi food"]
    clock.advance(timedelta(minutes=11))
    scenario.primary.queue_tool_call("add_to_things_to_buy", buy("Litter"))
    scenario.primary.queue_text("Added.")
    await scenario.say("Husband", "Add litter to things to buy, make it the clumping kind")
    assert "Litter" in open_items(scenario)


async def test_make_it_a_task_takes_the_item_off(scenario: Scenario) -> None:
    """Reply 703: the task was made, and the item stayed on the list."""
    await meow_meow(scenario)
    scenario.primary.queue_tool_call(
        "create_task",
        {"effort": 1, "check_in": False, "due_date": "", "assign_to": "me", "from_time": "",
         "importance": "normal", "kind": "errand", "steps": [], "due_time": "",
         "title": "Buy Meow Meow food"},
    )  # fmt: skip
    scenario.primary.queue_text("Made it a task.")
    await scenario.say("Husband", "Make it a task, not an item in a list")
    assert "Buy Meow Meow food" in titles(scenario)
    assert open_items(scenario) == []
    assert "It took Meow Meow food off Things to Buy." in tool_result(scenario)


async def test_rename_alone_and_an_item_not_there(scenario: Scenario) -> None:
    await meow_meow(scenario)
    scenario.primary.queue_tool_call(
        "change_list_item",
        {"list": "Things to Buy", "item": "Meow Meow food", "rename": "Mimi food",
         "to_task": False},
    )  # fmt: skip
    scenario.primary.queue_text("Renamed.")
    await scenario.say("Husband", "Make it Mimi food")
    assert open_items(scenario) == ["Mimi food"]
    assert titles(scenario) == []
    assert scenario.app.services.get(keys.buying).kind_of("Mimi food") == "other"
    scenario.primary.queue_tool_call(
        "change_list_item",
        {"list": "Things to Buy", "item": "dog food", "rename": "", "to_task": True},
    )  # fmt: skip
    scenario.primary.queue_text("Which?")
    await scenario.say("Husband", "make the dog food a task")
    assert "On it: Mimi food" in tool_result(scenario)
