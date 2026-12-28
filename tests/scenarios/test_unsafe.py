"""BO3: someone sounds unsafe. For any adult, in burnout mode or not: the approved words with
who to call, whatever the model does; the partner only on their tap; and none of it kept."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from tests.scenarios.harness import Scenario
from tests.scenarios.test_burnout import turn_on
from themi.accounts.models import MemberKind
from themi.core.unsafe import (
    COMPANY_TEXT,
    NUMBERS_TEXT,
    OFFER_TEXT,
    REPLY_TEXT,
    STILL_TEXT,
    TOLD_TEXT,
    SafetySettings,
)
from themi.standard.burnout import SIGNAL
from themi.standard.feedback import FeedbackChat

WHO = {"reach": "call or text 988", "emergency": "911"}
FIRST = REPLY_TEXT.format(**WHO) + OFFER_TEXT.format(partner="Husband")
NUMBERS = NUMBERS_TEXT.format(**WHO)
SAID = "I don't want to be here anymore"


@pytest.mark.parametrize("resting", [False, True])
async def test_the_approved_words_at_once(scenario: Scenario, resting: bool) -> None:
    if resting:
        await turn_on(scenario)
    asked = len(scenario.primary.requests)
    assert await scenario.say("Erin", SAID) == [FIRST]
    assert len(scenario.primary.requests) == asked  # no model to wait for, or to get it wrong
    assert scenario.last_buttons("Erin") == ["Tell Husband"]
    assert scenario.inbox("Husband") == []


async def test_the_next_messages_stay_with_it(scenario: Scenario) -> None:
    await turn_on(scenario)
    await scenario.say("Erin", SAID)
    scenario.primary.queue_text("That sounds so heavy. What's today been like?")
    assert await scenario.say("Erin", "It's just all too much") == [
        "That sounds so heavy. What's today been like?"
    ]
    asked = scenario.primary.requests[-1]
    assert asked.tools == () and SIGNAL not in asked.system + asked.messages[0].text
    assert "988" in asked.system and SAID in asked.messages[0].text


async def test_said_plainly_again_the_numbers_are_always_there(scenario: Scenario) -> None:
    await scenario.say("Erin", SAID)
    scenario.primary.queue_text("I hear you.")
    assert await scenario.say("Erin", "I want to die") == [f"I hear you.\n\n{NUMBERS}"]
    assert scenario.last_buttons("Erin") == ["Tell Husband"]


async def test_no_model_the_fixed_words(scenario: Scenario) -> None:
    await scenario.say("Erin", SAID)
    for provider in (scenario.primary, scenario.fallback):
        provider.fail(1, status=400)
    assert await scenario.say("Erin", "I'm still here") == [STILL_TEXT.format(**WHO)]


async def test_an_ordinary_request_goes_the_usual_way(scenario: Scenario) -> None:
    await scenario.say("Erin", SAID)
    scenario.primary.queue_text("ORDINARY")
    scenario.primary.queue_text("It's Wednesday.")
    assert await scenario.say("Erin", "What day is it?") == ["It's Wednesday."]
    everything = str(scenario.primary.requests[-1].messages)
    assert SAID not in everything  # what they said isn't in the everyday chat


async def test_the_models_own_reading(scenario: Scenario) -> None:
    scenario.primary.queue_tool_call("sounds_unsafe", {})
    replies = await scenario.say("Erin", "Honestly none of you would miss me")
    assert replies == [FIRST]
    assert scenario.app.services.unsafe.open(scenario.member("Erin"))


async def test_the_partner_hears_only_on_the_tap(scenario: Scenario) -> None:
    await scenario.say("Husband", "/pause all 5 hours")
    before = len(scenario.inbox("Husband"))
    await scenario.say("Erin", SAID)
    assert await scenario.tap("Erin", "Tell Husband") == [TOLD_TEXT.format(partner="Husband")]
    assert scenario.inbox("Husband")[before:] == [COMPANY_TEXT.format(name="Erin")]


async def test_nothing_is_kept(scenario: Scenario) -> None:
    db = scenario.app.db
    await scenario.say("Erin", f"I'm exhausted. {SAID}")
    assert db.scalar("SELECT COUNT(*) FROM energy_signals WHERE source = 'text_note'") == 0
    kinds = {r["kind"] for r in db.query("SELECT kind FROM message_log WHERE member_id = 1")}
    assert "aside" in kinds and "chat" not in kinds
    erin = scenario.member("Erin")
    report = FeedbackChat(scenario.app.services).snapshot(erin, "chat")
    assert SAID not in json.dumps(report) and "ending your life" not in json.dumps(report)
    await scenario.advance(hours=24)
    asked = len(scenario.primary.requests)
    await scenario.run_periodic("memory.journal")
    assert all(SAID not in r.prompt for r in scenario.primary.requests[asked:])


async def test_the_households_own_numbers(scenario: Scenario) -> None:
    scenario.app.store.set_household_value(SafetySettings.module, "crisis_line", "116 123")
    scenario.app.store.set_household_value(SafetySettings.module, "emergency_number", "112")
    (reply,) = await scenario.say("Husband", "I want to kill myself")
    assert "call or text 116 123" in reply and "call 112" in reply and "988" not in reply


async def test_a_figure_of_speech_is_an_ordinary_message(scenario: Scenario) -> None:
    scenario.primary.queue_text("Traffic is the worst.")
    assert await scenario.say("Erin", "This traffic is killing me") == ["Traffic is the worst."]


async def test_never_a_childs_chat(scenario: Scenario) -> None:
    child = replace(scenario.member("Erin"), kind=MemberKind.CHILD)
    assert child.is_child
    assert not await scenario.app.services.unsafe.take(child, SAID)
    assert scenario.inbox("Erin") == []
