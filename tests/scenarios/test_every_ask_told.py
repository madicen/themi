"""F81d (F80h's second run, 5 Dec): a turn that did several things says each one. The
chips and salsa, the folding chairs and the cat-carrier reminder went through, and the
reply gave only the event and task lines. The scenario's day is Wednesday 21 October 2026,
9 am, Los Angeles; Erin's calendar is linked."""

from __future__ import annotations

from tests.fakes.gcal_api import FakeGcal
from tests.scenarios.harness import Scenario
from tests.scenarios.test_travel import ready

__all__ = ["ready"]  # the fixture

PARTY = (
    "Saturday we're having people over at 6: put it on my calendar, add chips and salsa to "
    "the groceries, remind me Friday evening to clean the bathroom, and put folding chairs on "
    "Things to Buy"
)
VET = (
    "Tomorrow I have the vet at 11 and a haircut at 2: put both on my calendar, and remind "
    "me tomorrow morning to bring the cat carrier"
)


def event(title: str, day: str, start: str) -> dict[str, str]:
    return {"title": title, "date": day, "start": start, "end": "", "location": "",
            "calendar": "mine", "details": "", "unread": "", "before": "", "stop": ""}  # fmt: skip


def party_calls(scenario: Scenario) -> None:
    scenario.primary.queue_tool_calls(
        [
            ("add_calendar_event", event("Having people over", "2026-10-24", "18:00"), None),
            ("add_to_grocery_list", {"items": ["chips and salsa"]}, None),
            ("create_task",
             {"effort": 1, "check_in": False, "due_date": "2026-10-23", "assign_to": "me",
              "from_time": "", "importance": "normal", "kind": "physical", "steps": [],
              "due_time": "18:00", "title": "Clean the bathroom"}, None),
            ("add_to_things_to_buy",
             {"items": [{"name": "folding chairs", "store": "", "someday": False}]}, None),
        ]
    )  # fmt: skip


async def test_each_thing_done_is_said(scenario: Scenario, ready: FakeGcal) -> None:
    party_calls(scenario)
    scenario.primary.queue_text("Done.")
    said = "\n".join(await scenario.say("Erin", PARTY))
    assert "Having people over" in said and "Clean the bathroom" in said
    assert "chips and salsa" in said.lower()
    assert "folding chairs" in said.lower()
    assert "Done." not in said


async def test_a_reminder_among_events_is_said(scenario: Scenario, ready: FakeGcal) -> None:
    scenario.primary.queue_tool_calls(
        [
            ("add_calendar_event", event("Vet", "2026-10-22", "11:00"), None),
            ("add_calendar_event", event("Haircut", "2026-10-22", "14:00"), None),
            ("add_reminder",
             {"date": "2026-10-22", "time": "09:00", "text": "Bring the cat carrier",
              "also": False}, None),
        ]
    )  # fmt: skip
    scenario.primary.queue_text("Done.")
    said = "\n".join(await scenario.say("Erin", VET))
    assert "Vet" in said and "Haircut" in said
    assert "Reminder set for" in said and "Bring the cat carrier" in said


async def test_what_the_reply_names_isnt_said_twice(scenario: Scenario, ready: FakeGcal) -> None:
    party_calls(scenario)
    scenario.primary.queue_text("Chips and salsa are on the groceries, and the chairs too.")
    said = "\n".join(await scenario.say("Erin", PARTY))
    assert said.lower().count("chips and salsa") == 1
    assert said.lower().count("folding chairs") == 0  # "the chairs" named it
