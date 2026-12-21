"""F109c: an event Themi made and someone deleted in Google Calendar is gone, not "already on
your calendar" (reply 797), and "put it back" makes it again as it was, at once. The day is
Wednesday 21 October 2026, from 9 am."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.scenarios.harness import Scenario
from tests.scenarios.test_calendar_events import local, on_primary
from tests.scenarios.test_travel import ready, tool_result
from tests.scenarios.test_triage import ERIN
from themi import clock

__all__ = ["ready"]

PLACE = "Smile Dental"
OOPS = "I accidentally deleted the dentist from my Google calendar. Can you put it back?"


def dentist(**more: str) -> dict[str, str]:
    return {"title": "Dentist", "date": "2026-10-21", "start": "15:00", "end": "16:00",
            "location": PLACE, "calendar": "mine", **more}  # fmt: skip


async def call(scenario: Scenario, text: str, tool: str, args: dict[str, Any]) -> str:
    scenario.primary.queue_tool_call(tool, args)
    scenario.primary.queue_text("Okay.")
    return " ".join(await scenario.say("Erin", text))


@pytest.fixture
async def made(scenario: Scenario, ready: FakeGcal) -> str:
    await call(scenario, "Put the dentist on my calendar at 3", "add_calendar_event", dentist())
    return on_primary(ready)["Dentist"]["id"]


def deleted_at(scenario: Scenario, event_id: str) -> str | None:
    return scenario.app.db.scalar(
        "SELECT deleted_at FROM themi_events WHERE event_id = ?", (event_id,)
    )


@pytest.mark.parametrize("read_since", [False, True])
@pytest.mark.parametrize("bare", [False, True])
async def test_put_it_back_makes_it_again_as_it_was(
    scenario: Scenario, ready: FakeGcal, made: str, read_since: bool, bare: bool
) -> None:
    clock.advance(timedelta(minutes=5))
    ready.delete_event(ERIN, made)
    if read_since:
        await scenario.run_periodic("calendar.busy")
    args = dentist(start="", end="", location="") if bare else dentist()
    said = await call(scenario, OOPS, "add_calendar_event", args)
    back = on_primary(ready)["Dentist"]
    assert back["start"]["dateTime"] == local(15) and back["location"] == PLACE
    assert back["id"] != made
    assert "On your calendar: Dentist, Wed 21 Oct, 3-4 pm" in said + tool_result(scenario)
    assert deleted_at(scenario, made)


async def test_one_still_there_is_already_on(
    scenario: Scenario, ready: FakeGcal, made: str
) -> None:
    await call(scenario, OOPS, "add_calendar_event", dentist())
    assert "Already on your calendar" in tool_result(scenario)
    assert len(ready.live(ERIN)) == 1


async def test_when_google_cant_be_asked_it_isnt_said_to_be_there(
    scenario: Scenario, ready: FakeGcal, made: str
) -> None:
    ready.fail("get", 500, times=20)
    await call(scenario, OOPS, "add_calendar_event", dentist())
    result = tool_result(scenario)
    assert "Couldn't check" in result and "Already on" not in result


async def test_the_calendar_read_notices(scenario: Scenario, ready: FakeGcal, made: str) -> None:
    await scenario.run_periodic("calendar.busy")
    assert deleted_at(scenario, made) is None
    clock.advance(timedelta(minutes=5))
    ready.delete_event(ERIN, made)
    ready.fail("list_events", 500, times=20)
    await scenario.run_periodic("calendar.busy")
    assert deleted_at(scenario, made) is None  # not read: nothing known
    ready.failures.clear()
    await scenario.run_periodic("calendar.busy")
    assert deleted_at(scenario, made)


async def test_one_moved_far_off_in_google_isnt_gone(
    scenario: Scenario, ready: FakeGcal, made: str
) -> None:
    clock.advance(timedelta(minutes=5))
    ready.move_event(ERIN, made, "2026-12-21T15:00:00-08:00", "2026-12-21T16:00:00-08:00")
    await scenario.run_periodic("calendar.busy")
    assert deleted_at(scenario, made) is None


async def test_changing_or_deleting_one_thats_gone_says_so(
    scenario: Scenario, ready: FakeGcal, made: str
) -> None:
    ready.delete_event(ERIN, made)
    await call(
        scenario, "Move the dentist to 4", "change_calendar_event",
        {"event": "Dentist", "on": "", "calendar": "", "date": "", "start": "16:00", "end": "",
         "location": "", "title": "", "notes": "", "notes_mode": ""},
    )  # fmt: skip
    result = tool_result(scenario)
    assert "was deleted in Google Calendar" in result and "put it back" in result
    assert ready.live(ERIN) == []
    scenario.primary.queue_tool_call("add_calendar_event", dentist(start="", end="", location=""))
    scenario.primary.queue_text("It's back.")
    await scenario.say("Erin", "put it back please")
    again = on_primary(ready)["Dentist"]["id"]
    ready.delete_event(ERIN, again)
    await call(
        scenario, "Take the dentist off", "delete_calendar_event",
        {"event": "Dentist", "on": "", "calendar": ""},
    )  # fmt: skip
    assert "was deleted in Google Calendar" in tool_result(scenario)
