"""BO1: in burnout mode a medicine stays with its person, still comes, and when nobody answers
the partner is told (Michael, 2026-12-20). The audit found one with a time going to the partner
and one without a time asked of nobody. Wednesday 21 October 2026, 09:00, Pacific time."""

from __future__ import annotations

from datetime import datetime, time, timedelta

import pytest

from tests.scenarios.harness import Scenario
from tests.scenarios.test_burnout import turn_on
from tests.scenarios.test_focus import WED, board, task
from themi import clock
from themi.channels.outbox import Priority
from themi.standard.burnout_medicine import ASK_TEXT, PRIVATE_TOLD_TEXT, TOLD_TEXT
from themi.standard.tasks import NOT_SURE_TEXT

PILL = ASK_TEXT.format(title="Take my thyroid pill")


async def on(scenario: Scenario, *, hours: float = 0, minutes: float = 0) -> None:
    """Time passing five minutes at a time, with the follow-up job, as the app runs it."""
    for _ in range(int((hours * 60 + minutes) // 5)):
        await scenario.advance(minutes=5)
        await scenario.run_periodic("burnout.medicine")


def asked(scenario: Scenario, name: str = "Erin", text: str = PILL) -> int:
    return scenario.inbox(name).count(text)


async def test_one_with_a_time_stays_hers_and_comes_at_its_time(scenario: Scenario) -> None:
    pill = await task(scenario, "Erin", "Take my thyroid pill", due_time=time(14))
    await turn_on(scenario)
    erin = scenario.member("Erin")
    await scenario.run_periodic("burnout.hand_over")
    assert board(scenario).get(pill.id).assignee == erin.id
    await on(scenario, hours=4, minutes=50)
    assert asked(scenario) == 0
    await on(scenario, minutes=15)
    assert asked(scenario) == 1
    assert scenario.last_buttons("Erin") == ["Taken", "Not sure"]


async def test_one_without_a_time_is_still_asked_about(scenario: Scenario) -> None:
    await task(scenario, "Erin", "Take my thyroid pill")
    await turn_on(scenario)
    assert asked(scenario) == 0  # the first reply comes alone
    await on(scenario, minutes=35)
    assert asked(scenario) == 1


async def test_one_due_on_a_later_day_comes_that_morning(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    await board(scenario).create(
        erin, "Take my thyroid pill", "physical", 1, WED + timedelta(days=1), assignee=erin
    )
    await turn_on(scenario)
    await on(scenario, hours=8)
    assert asked(scenario) == 0
    await on(scenario, hours=17)  # 10:00 the next day
    assert asked(scenario) >= 1


async def test_nobody_answers_once_more_and_then_the_partner(scenario: Scenario) -> None:
    await task(scenario, "Erin", "Take my thyroid pill")
    await turn_on(scenario)
    told = TOLD_TEXT.format(title="Take my thyroid pill", name="Erin")
    await on(scenario, hours=1, minutes=20)
    assert asked(scenario) == 1
    await on(scenario, minutes=20)
    assert asked(scenario) == 2 and told not in scenario.inbox("Husband")
    await on(scenario, hours=1)
    assert scenario.inbox("Husband").count(told) == 1
    assert scenario.last_buttons("Husband") == ["It's taken", "I'll check"]
    await on(scenario, hours=4)
    assert asked(scenario) == 2 and scenario.inbox("Husband").count(told) == 1
    assert "burnout" not in " ".join(scenario.inbox("Husband")).lower()


async def test_the_partner_says_its_taken(scenario: Scenario) -> None:
    pill = await task(scenario, "Erin", "Take my thyroid pill")
    await turn_on(scenario)
    await on(scenario, hours=3)
    await scenario.tap("Husband", "I'll check")
    assert board(scenario).get(pill.id).status == "open"


async def test_its_taken_closes_it(scenario: Scenario) -> None:
    pill = await task(scenario, "Erin", "Take my thyroid pill")
    await turn_on(scenario)
    await on(scenario, hours=3)
    await scenario.tap("Husband", "It's taken")
    assert board(scenario).get(pill.id).status == "done"


@pytest.mark.parametrize("answer", ["Taken", "Not sure", "tick"])
async def test_an_answer_stops_it(scenario: Scenario, answer: str) -> None:
    pill = await task(scenario, "Erin", "Take my thyroid pill")
    await turn_on(scenario)
    await on(scenario, minutes=35)
    if answer == "tick":  # on the wall, say
        await board(scenario).complete(pill.id, scenario.member("Erin"))
    else:
        await scenario.tap("Erin", answer)
    assert board(scenario).get(pill.id).status == ("open" if answer == "Not sure" else "done")
    if answer == "Not sure":
        assert scenario.edits("Erin")[-1]["text"] == NOT_SURE_TEXT
    await on(scenario, hours=4)
    assert asked(scenario) == 1
    assert not any("ticked off" in t for t in scenario.inbox("Husband"))


async def test_ticked_while_the_partners_message_waits(scenario: Scenario) -> None:
    """It waits out the partner's break; ticked meanwhile, it's never sent."""
    pill = await task(scenario, "Erin", "Take my thyroid pill")
    await turn_on(scenario)
    scenario.app.outbox.pauses.pause(
        scenario.member("Husband"), "everything", scenario_now() + timedelta(hours=5)
    )
    await on(scenario, hours=3)
    await board(scenario).complete(pill.id, scenario.member("Erin"))
    await on(scenario, hours=5)
    assert not any("ticked off" in t for t in scenario.inbox("Husband"))


def scenario_now() -> datetime:
    return clock.now()


async def test_a_private_one_isnt_named(scenario: Scenario) -> None:
    pill = await task(scenario, "Erin", "Take my thyroid pill")
    scenario.app.db.execute("UPDATE tasks SET off_displays = 1 WHERE id = ?", (pill.id,))
    await turn_on(scenario)
    await on(scenario, hours=3)
    assert PRIVATE_TOLD_TEXT.format(name="Erin") in scenario.inbox("Husband")
    assert not any("thyroid" in t for t in scenario.inbox("Husband"))


async def test_both_resting_nobody_else_is_told(scenario: Scenario) -> None:
    await scenario.say("Husband", "/burnout")
    await task(scenario, "Erin", "Take my thyroid pill")
    await turn_on(scenario)
    await on(scenario, hours=4)
    assert asked(scenario) == 2
    assert not any("ticked off" in t for t in scenario.inbox("Husband"))


async def test_a_break_still_holds_it(scenario: Scenario) -> None:
    await task(scenario, "Erin", "Take my thyroid pill")
    await turn_on(scenario)
    scenario.app.outbox.pauses.pause(
        scenario.member("Erin"), "break", scenario_now() + timedelta(hours=2)
    )
    await on(scenario, hours=1, minutes=30)
    assert asked(scenario) == 0
    await on(scenario, hours=1)
    assert asked(scenario) == 1


async def test_one_handed_on_before_this_comes_back(scenario: Scenario) -> None:
    pill = await task(scenario, "Erin", "Take my thyroid pill", due_time=time(14))
    await turn_on(scenario)
    husband, db = scenario.member("Husband"), scenario.app.db
    db.execute(
        "INSERT INTO burnout_handoffs (burnout_id, task_id, from_member, to_member, created_at) "
        "SELECT id, ?, member_id, ?, started_at FROM burnout",
        (pill.id, husband.id),
    )
    db.execute("UPDATE tasks SET assignee = ? WHERE id = ?", (husband.id, pill.id))
    await scenario.run_periodic("burnout.hand_over")
    assert board(scenario).get(pill.id).assignee == scenario.member("Erin").id


async def test_out_of_burnout_mode_nothing_changes(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    await board(scenario).create(erin, "Take my thyroid pill", "physical", 1, WED, assignee=erin)
    await on(scenario, hours=5)
    assert "Due today: Take my thyroid pill. Taken already, or later?" in scenario.inbox("Erin")
    assert not any("ticked off" in t for t in scenario.inbox("Husband"))


@pytest.mark.parametrize(
    "text",
    [PILL, ASK_TEXT.format(title="Take Wegovy"), PRIVATE_TOLD_TEXT.format(name="Erin"),
     TOLD_TEXT.format(title="Take Wegovy", name="Erin")],
)  # fmt: skip
async def test_the_shield_leaves_its_words_alone(scenario: Scenario, text: str) -> None:
    await scenario.app.services.outbox.send(scenario.member("Erin"), text, priority=Priority.REPLY)
    assert scenario.inbox("Erin")[-1] == text
