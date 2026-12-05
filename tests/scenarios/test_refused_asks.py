"""F81b (F80h's baseline, 5 Dec, "tomorrow's plan"): the drop-off was refused, never sent
again, and the reply told only of the rest, so it looked done. A refusal nothing put right
gets one round to be sent again, and is said by name if it still isn't. The scenario's day
is Wednesday 21 October 2026, 9 am, Los Angeles; Erin's calendar is linked."""

from __future__ import annotations

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.travel import FakeTravel
from tests.scenarios.harness import Scenario
from tests.scenarios.test_calendar_events import on_primary
from tests.scenarios.test_travel import IN_LAWS, ready
from themi.core.agent import FAILED_TEXT
from themi.core.refusals import REFUSED_NOTE

__all__ = ["ready"]  # the fixture

PLAN = (
    "Put on my calendar tomorrow: dentist at 9, then drop Allie at my in-laws with a stop "
    "at Costco on the way, and remind me to call the plumber after lunch"
)
DROP = "Drop Allie at the in-laws"
NOTE = REFUSED_NOTE.partition(":")[0]


def event(title: str, start: str, location: str = "", **more: str) -> dict[str, str]:
    return {"title": title, "date": "2026-10-22", "start": start, "end": "",
            "location": location, "calendar": "mine", "details": "", "unread": "",
            "before": "", "stop": "", **more}  # fmt: skip


def plan_calls(scenario: Scenario) -> None:
    scenario.primary.queue_tool_calls(
        [
            ("add_calendar_event", event("Dentist", "09:00"), None),
            ("add_calendar_event", event(DROP, "10:00", IN_LAWS, stop="Costco"), None),
        ]
    )


async def test_a_refusal_gets_a_round_to_be_sent_again(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.place(IN_LAWS, 37.75, -122.45)
    plan_calls(scenario)
    scenario.primary.queue_text("All set.")  # it ends with the drop-off refused
    scenario.primary.queue_tool_call("add_calendar_event", event(DROP, "10:00", IN_LAWS))
    scenario.primary.queue_text("Both on.")
    replies = await scenario.say("Erin", PLAN)
    note = scenario.primary.requests[2].messages[-1].text
    assert NOTE in note and f'"{DROP}"' in note and "isn't a kind of stop" in note
    events = on_primary(ready)
    assert "Dentist" in events and DROP in events
    said = " ".join(replies)
    assert "Not done" not in said


async def test_still_refused_its_said_by_name(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.place(IN_LAWS, 37.75, -122.45)
    plan_calls(scenario)
    scenario.primary.queue_text("All set.")
    scenario.primary.queue_text("All set.")  # after the note, still nothing sent
    replies = await scenario.say("Erin", PLAN)
    said = "\n".join(replies)
    assert "Dentist" in said
    assert said.endswith(f'Not done: {DROP}: "Costco" isn\'t a kind of stop on the way (gas is).')
    assert FAILED_TEXT not in said
    assert DROP not in on_primary(ready)
    assert len(scenario.primary.requests) == 3  # one extra round, no more


async def test_nothing_went_through_still_says_so(scenario: Scenario, ready: FakeGcal) -> None:
    scenario.primary.queue_tool_call("add_calendar_event", event(DROP, "10:00", IN_LAWS,
                                                                 stop="Costco"))  # fmt: skip
    scenario.primary.queue_text("Hmm.")
    scenario.primary.queue_text("Sorry, I couldn't add that.")
    replies = await scenario.say("Erin", "Drop Allie at the in-laws tomorrow, Costco on the way")
    assert "Not done" not in " ".join(replies)


async def test_the_same_refusal_twice_stops_with_no_extra_round(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.place(IN_LAWS, 37.75, -122.45)
    refused = event(DROP, "10:00", IN_LAWS, stop="Costco")
    scenario.primary.queue_tool_call("add_calendar_event", refused)
    scenario.primary.queue_tool_call("add_calendar_event", refused)
    scenario.primary.queue_tool_call("add_calendar_event", refused)
    scenario.primary.queue_text("I couldn't plan that stop.")
    await scenario.say("Erin", "Drop Allie at the in-laws tomorrow at 10, Costco on the way")
    assert not any(NOTE in r.messages[-1].text for r in scenario.primary.requests)
