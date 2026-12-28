"""P1 (from bug #29): each message sends only the tools it needs; `more_tools` adds a group
when the model finds it needs one."""

from __future__ import annotations

from datetime import date

from tests.fakes.groups import GROUPS, TOOL_GROUPS
from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.cookbook import load
from tests.fixtures.family import SeededFamily, adults
from tests.scenarios.harness import Scenario
from tests.scenarios.test_cooking import ALFREDO, items, show_alfredo
from tests.scenarios.test_leftovers import entry, noted
from themi.core import keys
from themi.standard.timing import Reply, router_numbers, week_of_replies
from themi_home.cooking_timers import CookingTimers


def sent(scenario: Scenario, index: int = -1) -> set[str]:
    return {t.name for t in scenario.primary.requests[index].tools}


async def test_a_plain_message_gets_the_core_only(scenario: Scenario) -> None:
    scenario.primary.queue_text("Hi!")
    await scenario.say("Erin", "Good morning")
    names = sent(scenario)
    assert {"create_task", "remember_fact", "propose_rule", "more_tools"} <= names
    assert not names & {"add_calendar_event", "create_list", "suggest_meals", "expect_email"}
    assert {"update_pantry", "set_task_schedule"} <= names  # P6: twins of core tools
    assert len(names) < len(scenario.app.services.tools.specs()) * 0.6


async def test_the_words_bring_their_group(scenario: Scenario) -> None:
    scenario.primary.queue_text("Sure.")
    await scenario.say("Erin", "What's on my calendar tomorrow?")
    assert "day_summary" in sent(scenario)  # (event tools exist only with Google set up)
    scenario.primary.queue_text("Okay.")
    await scenario.say("Erin", "Make a packing list for the trip")
    assert {"create_list", "add_to_list"} <= sent(scenario)
    scenario.primary.queue_text("Okay.")
    await scenario.say("Erin", "and add sunscreen")  # the last messages count too
    assert "add_to_list" in sent(scenario)


async def test_more_tools_brings_a_group_mid_turn(scenario: Scenario) -> None:
    scenario.primary.queue_tool_call("more_tools", {"groups": ["pantry"]})
    scenario.primary.queue_text("Done.")
    await scenario.say("Erin", "Hmm, what should we do about that")
    assert "suggest_meals" not in sent(scenario, -2)
    assert "suggest_meals" in sent(scenario, -1)  # the next step has it


def offered(scenario: Scenario, index: int) -> list[str]:
    chats = [r for r in scenario.primary.requests if r.op == "chat"]
    (spec,) = [t for t in chats[index].tools if t.name == "more_tools"]
    return spec.input_schema["properties"]["groups"]["items"]["enum"]


async def test_more_tools_offers_only_what_isnt_here(scenario: Scenario) -> None:
    # F33b (reply 237): 29 of 41 calls that week asked for groups already sent
    scenario.primary.queue_tool_call("more_tools", {"groups": ["pantry"]})
    scenario.primary.queue_text("Done.")
    await scenario.say("Erin", "Hmm, what should we do about that")
    assert "pantry" in offered(scenario, -2)
    assert offered(scenario, -1) == [g for g in offered(scenario, -2) if g != "pantry"]


def test_every_group_is_known_and_has_words() -> None:
    assert set(TOOL_GROUPS.values()) <= set(GROUPS)
    assert all(words for _, words in GROUPS.values())


async def test_the_evals_messages_bring_the_tools_they_need(scenario: Scenario) -> None:
    # The 2026-10-29 evals: without update_pantry or set_task_schedule, the model reached
    # for the grocery list and for a rule.
    for said, needed in [
        ("Used the last of the olive oil.", "update_pantry"),
        ("Just picked up eggs and coffee", "update_pantry"),
        ("The spinach needs using up by Friday", "update_pantry"),
        ("Always remind me about the bins on Tuesday evenings", "set_task_schedule"),
    ]:
        scenario.primary.queue_text("Okay.")
        await scenario.say("Erin", said)
        assert needed in sent(scenario), said


# ----- P3: how well the groups were chosen -------------------------------------------


async def test_each_reply_records_the_groups_it_sent(scenario: Scenario) -> None:
    scenario.primary.queue_text("Okay.")
    await scenario.say("Erin", "Make a packing list for the beach")
    scenario.primary.queue_tool_call("more_tools", {"groups": ["pantry"]})
    scenario.primary.queue_text("Done.")
    await scenario.say("Erin", "Hmm, what should we do about that")
    hit, missed = week_of_replies(scenario.app.db)
    assert hit.groups == ("lists",) and hit.groups_added == () and not hit.asked_for_more
    assert hit.tools_sent == len(sent(scenario, 0))
    # The last messages still call for lists; the model asked for the pantry's.
    assert missed.groups == ("lists",) and missed.groups_added == ("pantry",)
    assert missed.asked_for_more and missed.tools_sent == len(sent(scenario, 1))
    numbers = router_numbers([hit, missed])
    assert numbers is not None
    assert (numbers.count, numbers.missed, numbers.added_late) == (2, 1, [("pantry", 1)])


async def test_a_reply_with_only_the_core_records_no_groups(scenario: Scenario) -> None:
    scenario.primary.queue_text("Hi!")
    await scenario.say("Erin", "Hello")
    (reply,) = week_of_replies(scenario.app.db)
    assert reply.groups == () and reply.tools_sent == len(sent(scenario))


def test_replies_from_before_p3_are_left_out_of_the_numbers() -> None:
    old = Reply(1, 1, "2026-10-28T09:00:00Z", 4.0, 3.0, 0.0, 1.0, None, ())
    assert router_numbers([old]) is None


# ----- P5: every tool, to compare ----------------------------------------------------


async def test_every_tool_routing_sends_all_but_more_tools(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    scenario = Scenario(family, fake_telegram, tool_routing="all")
    await scenario.start()
    try:
        scenario.primary.queue_text("Hi!")
        await scenario.say("Erin", "Good morning")
        everything = {spec.name for spec in scenario.app.services.tools.specs()}
        assert sent(scenario) == everything - {"more_tools"}
        (reply,) = week_of_replies(scenario.app.db)  # P3 sees every group sent
        loaded = scenario.app.services.tools.group_names()  # CR8b: its modules' groups
        assert reply.groups == tuple(sorted(loaded)) and reply.tools_sent == len(everything) - 1
    finally:
        await scenario.stop()


# ----- EV3: what's going on at home brings its tools, not only the words ---------------


async def tools_for(scenario: Scenario, message: str) -> set[str]:
    scenario.primary.queue_text("Okay.")
    await scenario.say("Erin", message)
    return sent(scenario)


async def test_a_childs_name_brings_her_stages_tools(scenario: Scenario) -> None:
    """The school words had one family's nickname in them: any other child's did nothing."""
    assert "child_today" not in await tools_for(scenario, "Wren would like that")
    store, children = scenario.app.store, scenario.app.services.get(keys.children)
    erin = scenario.member("Erin")
    child = store.create_child(
        erin, "Lauren", date(2019, 5, 2), nickname="Wren", pronouns="she", guardians=adults(store)
    )
    assert "child_today" not in await tools_for(scenario, "Wren would like that")  # no stage yet
    children.turn_on(erin, child.id, "school")
    assert "child_today" in await tools_for(scenario, "What's Wren got on today?")
    assert "child_today" in await tools_for(scenario, "Is it Lauren's turn?")


async def test_a_running_timer_brings_the_timers(scenario: Scenario) -> None:
    question = "How long's left on the eggs?"
    assert "show_timers" not in await tools_for(scenario, question)
    scenario.app.services.get(CookingTimers).start_alone(scenario.member("Erin"), 6, "eggs")
    assert "show_timers" in await tools_for(scenario, question)


async def test_an_open_recipe_brings_the_cooking_tools(scenario: Scenario) -> None:
    load(scenario.app.services)
    note = "Note for next time: less salt in this"
    assert "cooking_note" not in await tools_for(scenario, note)
    await show_alfredo(scenario)
    scenario.primary.queue_structured(items(ALFREDO))
    await scenario.tap("Erin", "Cook this")
    for _ in range(5):  # so the recipe isn't one of the last few messages
        await tools_for(scenario, "Good morning")
    assert "cooking_note" in await tools_for(scenario, note)


async def test_whats_in_the_fridge_brings_its_tools_by_name(scenario: Scenario) -> None:
    assert "fridge_update" not in await tools_for(scenario, "We finished the risotto")
    await noted(scenario, "There's leftover risotto in the fridge", entry("risotto"))
    for _ in range(5):  # so the fridge isn't one of the last few messages
        await tools_for(scenario, "Good morning")
    assert "fridge_update" in await tools_for(scenario, "We finished the risotto")
