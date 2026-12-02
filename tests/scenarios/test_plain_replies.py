"""CV4 (Erin's #314, #315): with /chat on, replies are plain: Themi does it, answers it, or
asks one question that moves it on. A reply that only sympathises gets one more step, then
becomes a one-tap question. The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

import pytest

from tests.scenarios.harness import Scenario
from tests.scenarios.test_conversation_mode import chat_on
from tests.scenarios.test_conversation_rework import agent_requests, feeder_task, turn
from themi.standard.conversation_mode import (
    LEFT_TEXT,
    ONE_TAP_TEXT,
    PLAIN_STYLE,
    PLATITUDE_NOTE,
    ConversationMode,
)

ERINS_PLATITUDES = [  # replies 640, 643, 586, 657 and 683 on the Pi
    "That sounds so stressful to deal with out of nowhere. I am really sorry you are having "
    "to navigate that on top of everything else.",
    "That sounds like a really nice way to spend some quiet time.",
    "That is quite a job to take on.",
    "Mm, I hear you.",
    "That sounds like a heavy read, especially coming from a friend. Books like that can "
    "really stick with you for a while after you finish the last page.",
]


@pytest.mark.parametrize("reply", ERINS_PLATITUDES)
def test_erins_platitudes_are_caught(reply: str) -> None:
    assert ConversationMode.is_platitude(reply)


@pytest.mark.parametrize(
    "reply",
    [
        "Made it urgent: Refill upstairs Juneau feeder (due Wed 21 Oct). That sounds stressful.",
        "Ishmael is a 1992 novel by Daniel Quinn. Want it on Books to read?",
        "That sounds stressful. Want me to make it a task for Michael?",
        "Shingles is contagious until every blister has scabbed over.",
    ],
)
def test_a_reply_that_does_answers_or_asks_isnt(reply: str) -> None:
    assert not ConversationMode.is_platitude(reply)


async def test_the_style_is_in_her_context_only_while_it_is_on(scenario: Scenario) -> None:
    scenario.primary.queue_text("Which list?")
    await scenario.say("Erin", "long day")
    assert "Reply style:" not in agent_requests(scenario)[-1].messages[-1].text
    await chat_on(scenario)
    await turn(scenario, "long day", "Want the evening kept quiet?")
    assert f"Reply style: {PLAIN_STYLE}" in agent_requests(scenario)[-1].messages[-1].text


async def test_bug_313_filler_gets_another_step_and_does_it(scenario: Scenario) -> None:
    """The scenario from CV4: "Juneau is basically out of food" with a model that first says
    "Mm, I hear you." ends with the feeder made urgent, never the platitude."""
    task_id = await feeder_task(scenario)
    await chat_on(scenario)
    scenario.primary.queue_text("Mm, I hear you.")
    scenario.primary.queue_tool_call("set_task_importance", {"task_id": task_id,
                                                             "importance": "high"})  # fmt: skip
    scenario.primary.queue_text("Juneau's covered.")
    replies = await scenario.say("Erin", "Juneau is basically out of food")
    assert not any("hear you" in r for r in replies)
    assert replies[0].startswith("Made it urgent: Refill upstairs Juneau feeder")
    assert PLATITUDE_NOTE in str(agent_requests(scenario)[1].messages[-1].content)


async def test_filler_twice_becomes_the_one_tap_question(scenario: Scenario) -> None:
    await chat_on(scenario)
    scenario.primary.queue_text("That sounds like a really nice way to spend some quiet time.")
    scenario.primary.queue_text("What a nice way to spend time.")
    replies = await scenario.say("Erin", "I wanted someone to print d30/d32 line art for me")
    assert replies == [ONE_TAP_TEXT]
    assert scenario.last_buttons("Erin") == ["Make it a task", "Leave it"]


async def test_leave_it_keeps_nothing(scenario: Scenario) -> None:
    await chat_on(scenario)
    scenario.primary.queue_text("Mm, I hear you.")
    scenario.primary.queue_text("Mm, I hear you.")
    await scenario.say("Erin", "the garage is such a mess")
    asked = len(scenario.primary.requests)
    assert await scenario.tap("Erin", "Leave it") == [LEFT_TEXT]
    assert len(scenario.primary.requests) == asked
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM tasks") == 0


async def test_make_it_a_task_asks_the_agent_to(scenario: Scenario) -> None:
    await chat_on(scenario)
    scenario.primary.queue_text("Mm, I hear you.")
    scenario.primary.queue_text("Mm, I hear you.")
    await scenario.say("Erin", "we'll need to do laundry at some point soon ish")
    scenario.primary.queue_text("Which list?")
    await scenario.tap("Erin", "Make it a task")
    assert "Make that a task for me, no date" in agent_requests(scenario)[-1].messages[-1].text


async def test_with_it_off_a_kind_reply_is_left_alone(scenario: Scenario) -> None:
    scenario.primary.queue_text("That sounds stressful.")
    assert await scenario.say("Erin", "long day") == ["That sounds stressful."]
