"""F83f (Michael's bug #339, 13 Dec: "that took way more messages than it should have"): an
errand at a saved place and a time is an event in the first reply, at that place's address,
and a corrected word in a task's title is corrected in its steps. The scenario's day is
Wednesday 21 October 2026, from 9 am, Los Angeles; Erin's calendar is linked."""

from __future__ import annotations

from datetime import date
from typing import Any

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.travel import FakeTravel
from tests.scenarios.harness import Scenario
from tests.scenarios.test_task_changes import board, tool_results, update
from tests.scenarios.test_travel import ready
from themi.core import keys

__all__ = ["ready"]  # the fixture

BIRDS = "183 Utah Ave, South San Francisco, CA 94080"
FIRST = "We need to pick up Lysol from the Bird Hotel at 4:00"
TASK: dict[str, Any] = {
    "title": "Pick up Lysol from the Bird Hotel", "kind": "errand", "effort": 2,
    "due_date": "2026-10-21", "from_time": "15:45", "due_time": "16:00", "assign_to": "me",
    "steps": ["Pick up Lysol from the Bird Hotel"], "check_in": False, "importance": "normal",
}  # fmt: skip
EVENT = {"title": "Pick up Lysol", "date": "2026-10-21", "start": "16:00", "end": "",
         "location": "Bird Hotel", "calendar": "mine", "details": "", "unread": ""}  # fmt: skip


def save_birds(scenario: Scenario, fake_travel: FakeTravel) -> None:
    memory = scenario.app.services.maybe(keys.memory)
    assert memory is not None
    memory.places.save(scenario.member("Husband"), "San Francisco Bird Hotel", BIRDS)
    fake_travel.place(BIRDS, 37.65, -122.40)


def cards(scenario: Scenario) -> list[str]:
    rows = scenario.app.db.query("SELECT summary FROM pending_actions ORDER BY id")
    return [r["summary"] for r in rows]


async def test_bug_339_an_errand_at_a_place_and_a_time_is_an_event(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    save_birds(scenario, fake_travel)
    scenario.primary.queue_tool_call("create_task", TASK)
    scenario.primary.queue_tool_call("add_calendar_event", EVENT)
    scenario.primary.queue_text("It's ready to go on.")
    replies = await scenario.say("Erin", FIRST)
    offered = {t.name for t in scenario.primary.requests[0].tools}
    assert "add_calendar_event" in offered  # its words reach the calendar's tools
    assert board(scenario).open_for(scenario.member("Erin")) == []
    assert len(cards(scenario)) == 1
    assert BIRDS in cards(scenario)[0] and "4-5 pm" in cards(scenario)[0]
    assert not any("wasn't" in r or "didn't" in r for r in replies)


async def test_a_task_they_call_one_or_with_a_deadline_stays_a_task(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    save_birds(scenario, fake_travel)
    for title, said in (
        ("Ring the Bird Hotel", "Remind me to ring the Bird Hotel at 4"),
        ("Drop the cage off", "Drop the cage off at the Bird Hotel by 4"),
        ("Buy seed", "Buy seed at 4"),  # nowhere they saved
    ):
        scenario.primary.queue_tool_call("create_task", {**TASK, "title": title, "steps": []})
        scenario.primary.queue_text("Added.")
        await scenario.say("Erin", said)
    titles = {t.title for t in board(scenario).open_for(scenario.member("Erin"))}
    assert titles == {"Ring the Bird Hotel", "Drop the cage off", "Buy seed"}


async def test_bug_339_a_corrected_word_is_corrected_in_the_steps(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    task = await board(scenario).create(
        erin, TASK["title"], "errand", 2, date(2026, 10, 21), assignee=erin,
        steps=["Pick up Lysol from the Bird Hotel", "Bring the carrier"],
    )  # fmt: skip
    scenario.primary.queue_tool_call(
        "update_task", update(task.id, title="Pick up Lysa from the Bird Hotel")
    )
    scenario.primary.queue_text("Done.")
    replies = await scenario.say("Erin", "Lysa, not lysol")
    changed = board(scenario).get(task.id)
    assert changed.title == "Pick up Lysa from the Bird Hotel"
    assert changed.steps == ("Pick up Lysa from the Bird Hotel", "Bring the carrier")
    assert replies == ["It's now: Pick up Lysa from the Bird Hotel, in its steps too."]


async def test_another_verb_leaves_the_steps(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    task = await board(scenario).create(
        erin, "Call the dentist", "call", 1, None, assignee=erin, steps=["Call 555-1234"]
    )
    scenario.primary.queue_tool_call("update_task", update(task.id, title="Email the dentist"))
    scenario.primary.queue_text("Done.")
    await scenario.say("Erin", "Change calling the dentist to emailing them")
    assert board(scenario).get(task.id).steps == ("Call 555-1234",)
    assert "Steps: Call 555-1234" in tool_results(scenario)[-1]
