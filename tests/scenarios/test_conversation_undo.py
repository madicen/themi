"""CM1c's undo on the agent's path (CV2): "that wasn't a task" or "undo that" takes back what
the person's last message made, within the hour. Replaces tests/scenarios/test_sidecar_undo.py.
The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from tests.scenarios.harness import Scenario
from tests.scenarios.test_conversation_mode import chat_on
from tests.scenarios.test_conversation_rework import things_to_buy, turn
from tests.scenarios.test_twins import TASK
from themi.standard.conversation_mode import NOTHING_TO_UNDO_TEXT


def open_titles(scenario: Scenario) -> list[str]:
    rows = scenario.app.db.query("SELECT title FROM tasks WHERE status = 'open' ORDER BY id")
    return [r["title"] for r in rows]


async def made_a_vet_task(scenario: Scenario) -> None:
    await chat_on(scenario)
    vet = {"title": "Call the vet", **TASK}
    await turn(scenario, "ugh, I need to call the vet Thursday", "", ("create_task", vet))
    assert "Call the vet" in open_titles(scenario)


async def test_that_wasnt_a_task_takes_it_back(scenario: Scenario) -> None:
    await made_a_vet_task(scenario)
    asked = len(scenario.primary.requests)
    replies = await scenario.say("Erin", "that wasn't a task")
    assert replies == ['Taken back: "Call the vet".']
    assert "Call the vet" not in open_titles(scenario)
    assert len(scenario.primary.requests) == asked  # answered without the model


async def test_only_within_the_hour(scenario: Scenario) -> None:
    await made_a_vet_task(scenario)
    await scenario.advance(hours=2)
    assert await scenario.say("Erin", "undo that") == [NOTHING_TO_UNDO_TEXT]
    assert "Call the vet" in open_titles(scenario)


async def test_a_task_marked_done_is_opened_again(scenario: Scenario) -> None:
    await made_a_vet_task(scenario)
    [task_id] = [r["id"] for r in scenario.app.db.query("SELECT id FROM tasks WHERE title = ?",
                                                        ("Call the vet",))]  # fmt: skip
    await scenario.advance(minutes=5)
    await turn(scenario, "vet's all sorted, phew", "", ("complete_task", {"task_id": task_id}))
    assert "Call the vet" not in open_titles(scenario)
    replies = await scenario.say("Erin", "no, that's not a task")
    assert 'Taken back: "Call the vet" is open again.' in replies  # reopen nudges as usual
    assert "Call the vet" in open_titles(scenario)


async def test_a_list_add_comes_off(scenario: Scenario) -> None:
    await chat_on(scenario)
    item = {"name": "opaque/mirror sunglasses", "store": "", "someday": False}
    await turn(
        scenario, "I would like some opaque/mirror sunglasses", "",
        ("add_to_things_to_buy", {"items": [item]}),
    )  # fmt: skip
    assert things_to_buy(scenario)
    replies = await scenario.say("Erin", "undo that")
    assert replies == ["Taken back: opaque/mirror sunglasses (off Things to Buy)."]
    assert not things_to_buy(scenario)


async def test_with_the_mode_off_its_the_usual_agent(scenario: Scenario) -> None:
    scenario.primary.queue_text("Which one?")
    await scenario.say("Erin", "undo that")
    assert scenario.primary.requests[0].tools
