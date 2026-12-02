"""CV1: with conversation mode on, every message goes to the agent with tools, and a need
said in passing is acted on in the same turn. The turns are Erin's own from the Pi
(2026-11-26 to 2026-12-02, her say-so 2026-12-02), with Michael as "Husband". They replace
CM1b's sidecar scenarios (tests/scenarios/test_sidecar.py), whose behaviour they keep.
The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from typing import Any

from tests.scenarios.harness import Scenario
from tests.scenarios.test_conversation_mode import chat_on
from tests.scenarios.test_twins import TASK
from themi.ai.types import CallKind
from themi.core import keys


async def turn(scenario: Scenario, said: str, reply: str, *calls: tuple[str, dict]) -> list[str]:
    """`said` gets the agent: it makes `calls` (if any), then answers `reply`."""
    if calls:
        scenario.primary.queue_tool_calls([(n, a, None) for n, a in calls])
    scenario.primary.queue_text(reply)
    return await scenario.say("Erin", said)


def task_row(scenario: Scenario, like: str) -> dict[str, Any] | None:
    return scenario.app.db.one("SELECT * FROM tasks WHERE title LIKE ?", (like,))


def things_to_buy(scenario: Scenario) -> list[tuple[str, str]]:
    rows = scenario.app.db.query(
        "SELECT i.name, m.name AS who FROM list_items i JOIN lists l ON l.id = i.list_id "
        "LEFT JOIN members m ON m.id = i.added_by WHERE l.purpose = 'things_to_buy'"
    )
    return [(r["name"], r["who"]) for r in rows]


def cards(scenario: Scenario) -> list[dict[str, Any]]:
    return scenario.app.db.query("SELECT * FROM pending_actions WHERE status = 'pending'")


def agent_requests(scenario: Scenario) -> list:
    return [r for r in scenario.primary.requests if r.kind is CallKind.INTERACTIVE]


async def test_the_said_in_passing_rule_is_the_agents(scenario: Scenario) -> None:
    await chat_on(scenario)
    await turn(scenario, "long day", "How are you holding up?")
    system = agent_requests(scenario)[0].system
    assert '"Prius needs gas"' in system
    assert "Michael will need to ask StackAdapt" in system
    assert "quietly read one turn" not in system


async def test_a_task_said_in_passing_is_made_in_the_same_turn(scenario: Scenario) -> None:
    """CM1b's vet scenario, now the agent's: the task is there when the reply goes."""
    await chat_on(scenario)
    vet = {"title": "Call the vet", **TASK, "due_date": "2026-10-22"}
    await turn(
        scenario, "ugh, I need to call the vet Thursday", "On your list.", ("create_task", vet)
    )
    assert task_row(scenario, "Call the vet") is not None
    assert not [r for r in scenario.primary.requests if r.kind is CallKind.BACKGROUND]


async def test_bug_291_at_some_point_we_need_to_is_a_shared_task(scenario: Scenario) -> None:
    """Erin, in burnout mode: "At some point we need to clean the garage". On both lists,
    no date, and nothing new comes to her about it while burnout mode is on."""
    from tests.scenarios.test_burnout import turn_on

    await turn_on(scenario)
    await chat_on(scenario)
    erin_saw = len(scenario.inbox("Erin"))
    garage = {"title": "Clean the garage", **TASK, "assign_to": "both"}
    await turn(
        scenario, "At some point we need to clean the garage", "On both lists.",
        ("create_task", garage),
    )  # fmt: skip
    row = task_row(scenario, "Clean the garage")
    assert row is not None and row["shared"] and row["due_on"] is None
    await scenario.advance(hours=30)
    assert not any("garage" in t for t in scenario.inbox("Erin")[erin_saw + 1 :])


async def test_bug_294_someone_for_me_is_the_partners_task(scenario: Scenario) -> None:
    await chat_on(scenario)
    husband_saw = len(scenario.inbox("Husband"))
    art = {"title": "Find and print d30/d32 line art for Erin to color", **TASK,
           "assign_to": "someone else"}  # fmt: skip
    await turn(
        scenario,
        "I wanted someone to print d30/d32 line art for me to color. Various representations",
        "For Husband.",
        ("create_task", art),
    )
    row = task_row(scenario, "Find and print%")
    assert row is not None and row["assignee"] == scenario.member("Husband").id
    assert len(scenario.inbox("Husband")) > husband_saw


async def test_bug_278_a_job_for_the_other_person_is_their_task(scenario: Scenario) -> None:
    """ "Husband will need to ask his work…": his task, with the details in its steps."""
    await chat_on(scenario)
    husband_saw = len(scenario.inbox("Husband"))
    job = {
        "title": "Ask work about Erin's specialists going out of network",
        **TASK,
        "assign_to": "Husband",
        "steps": ["Ask what happened", "Request continuity of care"],
    }
    await turn(
        scenario,
        "It seems all my specialists are suddenly out of network. Husband will need to ask "
        "his work to look into what happened there, and request continuity of care",
        "For Husband.",
        ("create_task", job),
    )
    row = task_row(scenario, "Ask work%")
    assert row is not None and row["assignee"] == scenario.member("Husband").id
    assert len(scenario.inbox("Husband")) > husband_saw


async def test_bug_299_the_pestie_is_a_shared_task(scenario: Scenario) -> None:
    await chat_on(scenario)
    pestie = {"title": "Spray the pestie around the house", **TASK, "assign_to": "both"}
    await turn(
        scenario, "We need to spray the pestie around the house soon", "On both lists.",
        ("create_task", pestie),
    )  # fmt: skip
    row = task_row(scenario, "Spray the pestie%")
    assert row is not None and row["shared"] and row["due_on"] is None
    assert not cards(scenario)


async def test_prius_gas_is_an_errand(scenario: Scenario) -> None:
    await chat_on(scenario)
    gas = {"title": "Get gas for the Prius", **TASK}
    await turn(scenario, "Prius needs gas", "On your list.", ("create_task", gas))
    assert task_row(scenario, "Get gas%") is not None


async def test_bug_296_something_she_would_like_goes_on_things_to_buy_at_once(
    scenario: Scenario,
) -> None:
    """Decided 2026-12-02: a list add from her own statement counts as asked for."""
    await chat_on(scenario)
    item = {"name": "opaque/mirror sunglasses", "store": "", "someday": False}
    await turn(
        scenario, "I would like some opaque/mirror sunglasses", "On Things to Buy.",
        ("add_to_things_to_buy", {"items": [item]}),
    )  # fmt: skip
    assert ("opaque/mirror sunglasses", "Erin") in things_to_buy(scenario)
    assert not cards(scenario)


async def test_an_item_not_in_her_words_still_waits_for_a_yes(scenario: Scenario) -> None:
    """Only her own words count: an item the model inferred keeps its tier."""
    await chat_on(scenario)
    item = {"name": "pacifier basket", "store": "", "someday": False}
    await turn(
        scenario, "our pacifiers keep disappearing", "Waiting on your yes.",
        ("add_to_things_to_buy", {"items": [item]}),
    )  # fmt: skip
    assert ("pacifier basket", "Erin") not in things_to_buy(scenario)
    assert cards(scenario)


async def test_aa_batteries_said_in_passing(scenario: Scenario) -> None:
    await chat_on(scenario)
    await turn(
        scenario, "ugh we keep running out of AA batteries, need to buy more", "On Things to Buy.",
        ("add_to_things_to_buy", {"items": [{"name": "AA batteries", "store": ""}]}),
    )  # fmt: skip
    assert ("AA batteries", "Erin") in things_to_buy(scenario)


async def test_burnout_mode_from_a_partners_words_is_refused(scenario: Scenario) -> None:
    await chat_on(scenario)
    await turn(
        scenario, "Husband is so burnt out lately, he could use burnout mode",
        "That's for him to turn on.", ("start_burnout", {}),
    )  # fmt: skip
    burnout = scenario.app.services.get(keys.burnout)
    assert burnout.current(scenario.member("Erin")) is None


async def test_her_own_burnout_mode_is_turned_on(scenario: Scenario) -> None:
    await chat_on(scenario)
    await turn(scenario, "honestly I'm burnt out, I want burnout mode", "", ("start_burnout", {}))
    burnout = scenario.app.services.get(keys.burnout)
    assert burnout.current(scenario.member("Erin")) is not None


async def test_someday_still_makes_nothing_on_its_own(scenario: Scenario) -> None:
    """CM1b: "I should really clean the garage someday" makes nothing (the model's rule; with
    no tool call nothing is made, and the reply claims nothing)."""
    await chat_on(scenario)
    before = scenario.app.db.query("SELECT id FROM tasks")
    replies = await turn(scenario, "I should really clean the garage someday", "Garages: endless.")
    assert scenario.app.db.query("SELECT id FROM tasks") == before
    assert replies == ["Garages: endless."]


async def feeder_task(scenario: Scenario) -> int:
    board = scenario.app.services.get(keys.taskboard)
    task = await board.create(
        scenario.member("Erin"), "Refill upstairs Juneau feeder", "physical", 1
    )
    return task.id


async def test_bug_313_out_of_food_makes_the_open_feeder_task_urgent(scenario: Scenario) -> None:
    """CV3, Erin's #313: "Juneau is basically out of food" got "Mm, I hear you." Now the open
    feeder task is due today and important, no second task, and the reply says so."""
    task_id = await feeder_task(scenario)
    await chat_on(scenario)
    replies = await turn(
        scenario,
        "Juneau is basically out of food",
        "Juneau's covered.",
        ("reschedule_task", {"task_id": task_id, "due_date": "2026-10-21", "due_time": "",
                             "from_time": ""}),
        ("set_task_importance", {"task_id": task_id, "importance": "high"}),
    )  # fmt: skip
    offered = {t.name for t in agent_requests(scenario)[0].tools}
    assert {"set_task_importance", "reschedule_task"} <= offered  # CV3: the schedules group
    row = scenario.app.db.one("SELECT * FROM tasks WHERE id = ?", (task_id,))
    assert row is not None
    assert row["importance"] == "high" and row["due_on"] == "2026-10-21"
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM tasks") == 1  # no second task
    assert replies[0].startswith("Made it urgent: Refill upstairs Juneau feeder (due Wed 21 Oct")


async def test_a_new_task_for_a_twin_is_refused_toward_the_open_one(scenario: Scenario) -> None:
    """CV3: a create_task for the same job is turned toward the open one (bug #132's check),
    whose result now names set_task_importance for an urgent one."""
    await feeder_task(scenario)
    await chat_on(scenario)
    refill = {"title": "Refill Juneau's feeder", **TASK}
    await turn(scenario, "Juneau is basically out of food", "Which one?", ("create_task", refill))
    result = str(scenario.primary.requests[-1].messages[-1].content)
    assert "set_task_importance high" in result
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM tasks") == 1
