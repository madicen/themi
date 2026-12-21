"""BO7: letting go while burnout mode is on, and coming back a little at a time."""

from __future__ import annotations

from datetime import date, time, timedelta
from typing import Any

import pytest

from tests.scenarios.harness import Scenario
from tests.scenarios.test_burnout import turn_on
from tests.scenarios.test_focus import WED, board, task, tool_result
from themi.channels.outbox import Priority
from themi.core import keys
from themi.standard import burnout_easing as words
from themi.standard.burnout import COVERED_TEXTS, Burnout
from themi.standard.repeat import Repeat
from themi.standard.tasks import Task


def burnout(scenario: Scenario) -> Burnout:
    return scenario.app.services.get(keys.burnout)


def later(days: int) -> date:
    return WED + timedelta(days=days)


async def chore(scenario: Scenario, title: str, **more: Any) -> Task:
    made = await task(scenario, "Erin", title)
    return await board(scenario).set_schedule(
        made.id, scenario.member("Erin"), repeat=Repeat("daily", start=WED), **more
    )


async def days(scenario: Scenario, count: float) -> None:
    for _ in range(int(count * 24)):
        await scenario.advance(hours=1)
        for job in ("burnout.hand_over", "burnout.ease", "tasks.schedules"):
            await scenario.run_periodic(job)


async def off(scenario: Scenario) -> str:
    (said,) = [t for t in await scenario.say("Erin", "/burnout off") if "Burnout mode" in t]
    return said


def brought(texts: list[str]) -> list[str]:
    return [t.split(":")[0] for t in texts if "if it suits today" in t]


def missed(scenario: Scenario, task_id: int) -> int:
    return scenario.app.db.scalar(
        "SELECT COUNT(*) FROM task_runs WHERE task_id = ? AND missed = 1", (task_id,)
    )


# ----- letting go -------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["roll", "catch_up", "next_day"])
async def test_a_round_that_passes_leaves_no_trace(scenario: Scenario, kind: str) -> None:
    mop = await chore(scenario, "Mop the floor", missed=kind)
    await turn_on(scenario)
    await days(scenario, 3)
    now = board(scenario).get(mop.id)
    assert missed(scenario, mop.id) == 0 and now.due_on is not None and now.due_on >= later(3)
    await off(scenario)
    assert not board(scenario).missed_on(later(2))


async def test_what_cant_slip_is_still_counted(scenario: Scenario) -> None:
    await scenario.say("Husband", "/burnout")  # nobody to hand it to
    fish = await chore(scenario, "Feed the fish")
    await turn_on(scenario)
    await days(scenario, 2)
    assert missed(scenario, fish.id)


async def test_a_date_thats_passed_goes_and_comes_back_only_after_a_try(
    scenario: Scenario,
) -> None:
    mail = await task(scenario, "Erin", "Sort the mail", WED - timedelta(days=2))
    bill = await task(scenario, "Erin", "Pay the rent", WED - timedelta(days=2))
    await turn_on(scenario)
    assert board(scenario).get(mail.id).due_on is None
    assert board(scenario).get(bill.id).due_on is not None
    await scenario.advance(hours=2)
    assert await off(scenario) == words.BRIEF_TEXT  # on by mistake: as it was
    assert board(scenario).get(mail.id).due_on == WED - timedelta(days=2)

    await turn_on(scenario)
    await days(scenario, 2)
    await off(scenario)
    assert board(scenario).get(mail.id).due_on is None


# ----- the ending -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("titles", "said"),
    [
        ([], "Burnout mode is off. Nothing piled up: the chores start fresh."),
        (["Sort the mail"], "Burnout mode is off. Nothing piled up: the chores start fresh, and "
         "one thing is still open whenever you'd like to see it."),
        (["Sort the mail", "Tidy the shed", "Dust the shelves"],
         "Burnout mode is off. Nothing piled up: the chores start fresh, and three things are "
         "still open whenever you'd like to see them."),
    ],
)  # fmt: skip
async def test_the_line_counts_whats_open(scenario: Scenario, titles: list[str], said: str) -> None:
    for title in titles:
        await task(scenario, "Erin", title, None)
    await chore(scenario, "Mop the floor")
    await turn_on(scenario)
    await days(scenario, 2)
    assert await off(scenario) == said
    if titles:
        assert scenario.last_buttons("Erin") == ["Show me"]
        await scenario.tap("Erin", "Show me")
        assert scenario.inbox("Erin")[-1].splitlines()[1:] == [f"• {t}" for t in titles]


async def test_said_in_chat_it_has_the_button_too(scenario: Scenario) -> None:
    await task(scenario, "Erin", "Sort the mail", None)
    await turn_on(scenario)
    await days(scenario, 1)
    scenario.primary.queue_tool_call("end_burnout", {})
    (said,) = await scenario.say("Erin", "burnout mode off")
    assert "one thing is still open" in said and scenario.last_buttons("Erin") == ["Show me"]


async def test_something_past_a_real_date_isnt_called_nothing(scenario: Scenario) -> None:
    await scenario.say("Husband", "/burnout")
    await task(scenario, "Erin", "Pay the rent", later(1))
    await turn_on(scenario)
    await days(scenario, 3)
    assert "Nothing piled up" not in await off(scenario)


# ----- the two weeks ----------------------------------------------------------------------------


async def full(scenario: Scenario) -> None:
    await task(scenario, "Erin", "Deep clean the oven", WED - timedelta(days=1), effort=3)
    await task(scenario, "Erin", "Sort the mail", WED - timedelta(days=1), effort=1)
    await task(scenario, "Erin", "Tidy the shed", None, effort=2)
    await chore(scenario, "Mop the floor")
    await chore(scenario, "Dust the shelves", missed="catch_up")


async def test_ten_days_on_and_three_weeks_after(scenario: Scenario) -> None:
    await full(scenario)
    await turn_on(scenario)
    await days(scenario, 10)
    await off(scenario)
    before = len(scenario.inbox("Erin"))
    await days(scenario, 0.5)
    assert not scenario.inbox("Erin")[before:]  # nothing on the day itself
    await days(scenario, 1)
    assert scenario.inbox("Erin")[before:] == [
        "Sort the mail: it's there if it suits today. It can stay put, too."
    ]
    assert scenario.last_buttons("Erin") == ["Done", "Not now"]
    await scenario.tap("Erin", "Not now")
    assert scenario.edits("Erin")[-1]["text"] == words.NOT_NOW_TEXT

    counts = []
    for _ in range(12):
        start = len(scenario.inbox("Erin"))
        await days(scenario, 1)
        counts.append(len(brought(scenario.inbox("Erin")[start:])))
    assert set(counts[:5]) == {1} and max(counts) == 2 and counts[-3:] == [2, 2, 2]
    await days(scenario, 7)
    after = scenario.inbox("Erin")[before:]
    assert not any("Was due" in t for t in after)
    assert "Deep clean the oven" in brought(after)  # everything had its turn


async def test_done_from_the_button_and_what_cant_slip_comes_as_usual(scenario: Scenario) -> None:
    mail = await task(scenario, "Erin", "Sort the mail", None)
    await turn_on(scenario)
    await days(scenario, 2)
    await off(scenario)
    await days(scenario, 1.25)
    await scenario.tap("Erin", "Done")
    assert board(scenario).get(mail.id).status == "done"
    before = len(scenario.inbox("Erin"))
    erin = scenario.member("Erin")
    await board(scenario).create(erin, "Buy stamps", "errand", 1, None, assignee=erin)  # new
    await task(scenario, "Erin", "Call the vet", later(3), due_time=time(23))
    await scenario.advance(hours=1)
    assert any("Buy stamps" in t for t in scenario.inbox("Erin")[before:])


async def test_everything_back(scenario: Scenario) -> None:
    await full(scenario)
    await turn_on(scenario)
    await days(scenario, 2)
    await off(scenario)
    before = len(scenario.inbox("Erin"))
    scenario.primary.queue_tool_call("everything_back", {})
    scenario.primary.queue_text("")
    assert await scenario.say("Erin", "give me everything back") == [words.BACK_TEXT]
    await days(scenario, 2)
    texts = scenario.inbox("Erin")[before:]
    assert not brought(texts) and any("Mop the floor" in t for t in texts)
    scenario.primary.queue_tool_call("everything_back", {})
    scenario.primary.queue_text("It is.")
    await scenario.say("Erin", "give me everything back")
    assert words.NOT_EASING_TEXT in tool_result(scenario)


async def test_back_in_again_is_one_word_with_nothing_about_last_time(scenario: Scenario) -> None:
    bill = await task(scenario, "Erin", "Pay the rent", later(4))
    await turn_on(scenario)
    await days(scenario, 2)
    await off(scenario)
    await days(scenario, 1)
    assert set(await scenario.say("Erin", "/burnout")) & set(COVERED_TEXTS)  # the usual reply
    before = len(scenario.inbox("Erin"))
    await days(scenario, 2)
    assert not brought(scenario.inbox("Erin")[before:])
    assert burnout(scenario).covered(scenario.member("Erin"))  # the partner still has it
    await off(scenario)
    assert board(scenario).get(bill.id).assignee == scenario.member("Husband").id


async def test_what_the_partner_has_stays_unless_theyd_rather_not(scenario: Scenario) -> None:
    bill = await task(scenario, "Erin", "Pay the rent", later(4))
    await turn_on(scenario)
    await days(scenario, 2)
    await off(scenario)
    husband, erin = scenario.member("Husband"), scenario.member("Erin")
    assert scenario.inbox("Husband")[-1] == (
        "Erin's picking things up again, a little at a time.\n\n"
        "With you a while longer, if that's okay: Pay the rent."
    )
    assert board(scenario).get(bill.id).assignee == husband.id
    await scenario.tap("Husband", "Give them back")
    assert scenario.edits("Husband")[-1]["text"] == "They've gone back to Erin."
    assert board(scenario).get(bill.id).assignee == erin.id


async def test_after_two_weeks_the_rest_goes_back(scenario: Scenario) -> None:
    fish = await chore(scenario, "Feed the fish")
    await turn_on(scenario)
    await days(scenario, 2)
    await off(scenario)
    assert board(scenario).get(fish.id).assignee == scenario.member("Husband").id
    await days(scenario, 15)
    assert board(scenario).get(fish.id).assignee == scenario.member("Erin").id


async def test_the_shield_leaves_its_words_alone(scenario: Scenario) -> None:
    open_ = words.OPEN_SOME.format(n="three")
    for text in (
        words.BRIEF_TEXT, words.OFF_TEXT.format(fresh=words.NOTHING_PILED, open="."),
        words.OFF_TEXT.format(fresh=words.FRESH, open=open_),
        words.OFF_TEXT.format(fresh=words.NOTHING_PILED, open=words.OPEN_ONE),
        words.EASE_TEXT.format(title="Sort the mail"), words.NOT_NOW_TEXT, words.BACK_TEXT,
        words.SHOW_TEXT.format(things="• Sort the mail"), words.KEEP_TEXT,
        words.STAYS_TEXT.format(name="Erin"), words.WENT_BACK_TEXT.format(name="Erin"),
        words.STAYS_WITH_TEXT.format(things="Pay the rent"),
    ):  # fmt: skip
        await scenario.app.services.outbox.send(
            scenario.member("Erin"), text, priority=Priority.REPLY
        )
        assert scenario.inbox("Erin")[-1] == text
