"""CV5-CV7 (Erin's #30): think it through. Her pacifier question of 2026-10-27 got a rule;
she asked for options, a pick, next steps decided together, and a record. The clock starts
Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

import json

import httpx

from tests.fixtures.web import sign_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_conversation_rework import agent_requests, things_to_buy
from tests.scenarios.test_twins import TASK
from themi.core import keys
from themi.energy.model import SOURCE_WEIGHTS
from themi.standard.talks import ENDED_TEXT, NONE_TEXT

PACIFIERS = "Moving forward, how can we avoid losing all our pacifiers?"
OPTIONS = [
    "A basket by the front door for every pacifier",
    "Clip each one to a strap",
    "A nightly round-up as part of the evening routine",
]


def talk_row(scenario: Scenario) -> dict:
    row = scenario.app.db.one("SELECT * FROM talks ORDER BY id DESC")
    assert row is not None
    return row


async def offered(scenario: Scenario) -> list[str]:
    scenario.primary.queue_tool_call("offer_talk", {"topic": "losing all our pacifiers"})
    return await scenario.say("Erin", PACIFIERS)


async def started(scenario: Scenario) -> None:
    await offered(scenario)
    scenario.primary.queue_tool_call("start_talk", {"topic": "losing all our pacifiers"})
    scenario.primary.queue_text("Where do they usually go missing?")
    await scenario.tap("Erin", "Think it through")


async def picked(scenario: Scenario) -> None:
    await started(scenario)
    scenario.primary.queue_tool_call("talk_options", {"options": OPTIONS})
    await scenario.say("Erin", "Everywhere, honestly. The car, the couch.")
    scenario.primary.queue_tool_call("talk_pick", {"choice": OPTIONS[0]})
    scenario.primary.queue_text("What makes a basket a good one for this?")
    await scenario.tap("Erin", "1")


async def test_a_problem_gets_the_offer_not_a_rule(scenario: Scenario) -> None:
    replies = await offered(scenario)
    assert replies == ["Want to think it through: losing all our pacifiers?"]
    assert scenario.last_buttons("Erin") == ["Think it through", "Just a quick idea"]
    assert "offer_talk" in {t.name for t in agent_requests(scenario)[0].tools}
    assert scenario.app.rulebook.drafts(scenario.member("Erin")) == []


async def test_think_it_through_starts_a_talk_with_its_tools(scenario: Scenario) -> None:
    await started(scenario)
    row = talk_row(scenario)
    assert (row["topic"], row["status"], row["stage"]) == (
        "losing all our pacifiers", "open", "understand",
    )  # fmt: skip
    asked = agent_requests(scenario)[-1]
    assert "Let's think it through: losing all our pacifiers" in asked.messages[0].text
    scenario.primary.queue_text("Where do they end up?")
    await scenario.say("Erin", "we lose them everywhere")
    last = agent_requests(scenario)[-1]
    assert {"talk_options", "talk_pick", "talk_actions"} <= {t.name for t in last.tools}
    assert "A talk is going on (think it through) about: losing all our pacifiers" in (
        last.messages[-1].text
    )


async def test_options_go_as_buttons_and_a_tap_picks(scenario: Scenario) -> None:
    await picked(scenario)
    assert scenario.last_buttons("Erin")[:3] == ["1", "2", "3"]
    row = talk_row(scenario)
    assert json.loads(row["options"]) == OPTIONS
    assert row["chosen"] == OPTIONS[0] and row["stage"] == "details"
    pick = agent_requests(scenario)[-1].messages[0].text
    assert f"Let's go with 1: {OPTIONS[0]}" in pick


async def test_the_quick_idea_is_a_plain_answer(scenario: Scenario) -> None:
    await offered(scenario)
    scenario.primary.queue_text("A basket by the door, or a clip on a strap.")
    replies = await scenario.tap("Erin", "Just a quick idea")
    assert replies == ["A basket by the door, or a clip on a strap."]
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM talks") == 0


async def test_a_plain_request_in_a_talk_still_works(scenario: Scenario) -> None:
    await started(scenario)
    scenario.primary.queue_tool_call(
        "add_to_things_to_buy", {"items": [{"name": "milk", "store": ""}]}
    )
    scenario.primary.queue_text("On Things to Buy.")
    await scenario.say("Erin", "add milk to things to buy")
    assert ("milk", "Erin") in things_to_buy(scenario)
    assert talk_row(scenario)["status"] == "open"


async def test_a_quiet_talk_pauses_and_think_picks_it_up(scenario: Scenario) -> None:
    await started(scenario)
    await scenario.advance(hours=25)
    await scenario.run_periodic("talks.pause")
    assert talk_row(scenario)["status"] == "paused"
    replies = await scenario.say("Erin", "/think")
    assert replies == ["Back to losing all our pacifiers. Where were we?"]
    assert talk_row(scenario)["status"] == "open"


async def test_one_open_talk_at_a_time(scenario: Scenario) -> None:
    await scenario.say("Erin", "/think the dentist")
    await scenario.say("Erin", "/think the car")
    rows = scenario.app.db.query("SELECT topic, status FROM talks ORDER BY id")
    assert [(r["topic"], r["status"]) for r in rows] == [
        ("the dentist", "paused"), ("the car", "open"),
    ]  # fmt: skip


async def actions_offered(scenario: Scenario) -> None:
    await picked(scenario)
    scenario.primary.queue_tool_call("talk_note", {"detail": "A basket with a lid, by the door"})
    scenario.primary.queue_text("Got it: a lidded basket by the door. Anything else?")
    await scenario.say("Erin", "one with a lid, by the front door")
    basket = {"items": [{"name": "lidded pacifier basket", "store": "", "someday": False}]}
    roundup = {"title": "Gather the pacifiers into the basket", **TASK, "assign_to": "both"}
    scenario.primary.queue_tool_call(
        "talk_actions",
        {"actions": [
            {"label": "Buy a lidded pacifier basket", "tool": "add_to_things_to_buy",
             "arguments": json.dumps(basket)},
            {"label": "A task for both: gather the pacifiers", "tool": "create_task",
             "arguments": json.dumps(roundup)},
            {"label": "Talk it over with Husband", "tool": "share", "arguments": "{}"},
            {"label": "Something Themi can't do", "tool": "teleport", "arguments": "{}"},
        ]},
    )  # fmt: skip
    await scenario.say("Erin", "that's it")


async def test_the_actions_card_ticks_and_does_them(scenario: Scenario) -> None:
    await actions_offered(scenario)
    assert scenario.last_buttons("Erin") == [
        "☐ Buy a lidded pacifier basket",
        "☐ A task for both: gather the pacifiers",
        "☐ Talk it over with Husband",
        "Do these",
        "None",
    ]  # the tool Themi doesn't have was never offered
    husband_saw = len(scenario.inbox("Husband"))
    await scenario.tap("Erin", "☐ Buy a lidded pacifier basket")
    await scenario.tap("Erin", "☐ Talk it over with Husband")
    [*_, edit] = scenario.telegram.calls("editMessageText")  # the card, edited in place
    assert "- ☑ Buy a lidded pacifier basket" in edit["text"]
    assert "- ☑ Talk it over with Husband" in edit["text"]
    replies = await scenario.tap("Erin", "Do these")
    assert ("lidded pacifier basket", "Erin") in things_to_buy(scenario)  # she ticked it
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM tasks") == 0  # not ticked
    shared = scenario.inbox("Husband")[husband_saw:]
    assert any(t.startswith("From Erin's talk about losing all our pacifiers") for t in shared)
    assert any(ENDED_TEXT.format(topic="losing all our pacifiers") in r for r in replies)
    row = talk_row(scenario)
    assert row["status"] == "done" and "lidded pacifier basket" in row["summary"]


async def test_none_does_nothing_and_ends_the_talk(scenario: Scenario) -> None:
    await actions_offered(scenario)
    replies = await scenario.tap("Erin", "None")
    assert NONE_TEXT in replies
    assert not things_to_buy(scenario) and talk_row(scenario)["status"] == "done"


async def test_the_partner_can_ask_to_talk(scenario: Scenario) -> None:
    await actions_offered(scenario)
    await scenario.tap("Erin", "☐ Talk it over with Husband")
    await scenario.tap("Erin", "Do these")
    erin_saw = len(scenario.inbox("Erin"))
    await scenario.tap("Husband", "Let's talk")
    assert "Husband would like to talk it over." in scenario.inbox("Erin")[erin_saw:]


def talk_signals(scenario: Scenario) -> list[float]:
    rows = scenario.app.db.query("SELECT value FROM energy_signals WHERE source = 'talk'")
    return [r["value"] for r in rows]


async def test_a_finished_talk_is_one_signal_weighted_below_her_words(
    scenario: Scenario,
) -> None:
    """CV7's Energy line: the load she took on, once, under her "talks" switch."""
    await actions_offered(scenario)
    await scenario.tap("Erin", "☐ Buy a lidded pacifier basket")
    await scenario.tap("Erin", "Do these")
    assert talk_signals(scenario) == [-0.5]
    assert SOURCE_WEIGHTS["talk"] < SOURCE_WEIGHTS["text_note"]


async def test_with_the_switch_off_no_signal(scenario: Scenario) -> None:
    scenario.app.db.execute(
        "UPDATE members SET tracking = ? WHERE id = ?",
        (json.dumps({"talks": False}), scenario.member("Erin").id),
    )
    await actions_offered(scenario)
    await scenario.tap("Erin", "☐ Buy a lidded pacifier basket")
    await scenario.tap("Erin", "Do these")
    assert talk_signals(scenario) == []


async def test_search_journal_finds_a_talk(scenario: Scenario) -> None:
    await actions_offered(scenario)
    await scenario.tap("Erin", "None")
    scenario.primary.queue_tool_call("search_journal", {"query": "pacifiers"})
    scenario.primary.queue_text("You chose a basket by the door.")
    await scenario.say("Erin", "what did we decide about the pacifiers?")
    result = str(agent_requests(scenario)[-1].messages[-1].content)
    assert "a talk about losing all our pacifiers" in result


async def test_the_talks_page_shows_only_her_own(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    talks = scenario.app.services.get(keys.talks)
    talks.start(scenario.member("Erin"), "the pacifiers")
    talks.start(scenario.member("Husband"), "his secret project")
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/talks")).text
    assert "the pacifiers" in page and "his secret project" not in page


async def test_an_offer_made_again_properly_says_nothing_more(scenario: Scenario) -> None:
    """EV1: the first call's arguments were wrong and the second's right; "Done." followed
    the offer."""
    scenario.primary.queue_tool_call("offer_talk", {"topic": "laundry", "options": ["a"]})
    scenario.primary.queue_tool_call("more_tools", {"groups": ["talks"]})
    scenario.primary.queue_tool_call("offer_talk", {"topic": "laundry on weekends"})
    scenario.primary.queue_text("")
    replies = await scenario.say("Erin", "How could we keep laundry to the weekends?")
    assert replies == ["Want to think it through: laundry on weekends?"]
