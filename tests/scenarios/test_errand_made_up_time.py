"""F110a (reply 801, 21 Dec): "Remind me to drop Allie off at the in-laws before the appointment
tomorrow" made the drop-off 2-2:30 pm for an appointment at 3, a time nobody said, so they had 45
minutes to wait. A stop before an event with a time nobody said is timed from the drives, and a stop
with no place is asked for its place, not a time. The day is Wednesday 21 October 2026, from 9 am;
home is 12 Main St."""

from __future__ import annotations

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.travel import FakeTravel
from tests.scenarios.harness import Scenario
from tests.scenarios.test_errand_and_event import CLINIC, DROP, add
from tests.scenarios.test_travel import HOME, IN_LAWS, local, ready, remember, tool_result
from tests.scenarios.test_triage import ERIN

__all__ = ["ready"]  # the fixture

ASKED = "Remind me to drop the kid off at the in-laws before the appointment today."


@pytest.fixture
async def clinic_at_3(scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel) -> FakeGcal:
    fake_travel.place(IN_LAWS, 37.75, -122.45)
    fake_travel.place(CLINIC, 37.72, -122.43)
    remember(scenario, f"Husband's parents live at {IN_LAWS}.")
    fake_travel.leg(HOME, IN_LAWS, 8)
    fake_travel.leg(IN_LAWS, CLINIC, 15)
    ready.add_event(ERIN, local(15), local(16), summary="Clinic", location=CLINIC)
    await scenario.run_periodic("calendar.busy")
    return ready


async def test_a_time_nobody_said_is_timed_from_the_drives(
    scenario: Scenario, clinic_at_3: FakeGcal
) -> None:
    """Reply 801's second call: the model's own 14:00-14:30, sent with before."""
    scenario.primary.queue_tool_call(
        "add_calendar_event", add(DROP, IN_LAWS, "14:00", "14:30", before="Clinic")
    )
    scenario.primary.queue_text("Added.")
    said = " ".join(await scenario.say("Erin", ASKED))
    assert "2-2:30 pm" not in said
    assert "2:30-2:45 pm" in said, said
    assert "leave there around 2:45 pm for Clinic at 3 pm" in said


async def test_a_time_they_said_is_kept(scenario: Scenario, clinic_at_3: FakeGcal) -> None:
    scenario.primary.queue_tool_call(
        "add_calendar_event", add(DROP, IN_LAWS, "14:00", "14:15", before="Clinic")
    )
    scenario.primary.queue_text("Added.")
    said = " ".join(
        await scenario.say("Erin", "Drop the kid off at the in-laws at 2, before the appointment")
    )
    assert "2-2:15 pm" in said


async def test_a_stop_with_no_place_asks_for_its_place_not_a_time(
    scenario: Scenario, clinic_at_3: FakeGcal
) -> None:
    """Reply 801's first call: before, with the location left out."""
    scenario.primary.queue_tool_call("add_calendar_event", add(DROP, "", before="Clinic"))
    scenario.primary.queue_text("One moment.")
    await scenario.say("Erin", ASKED)
    result = tool_result(scenario)
    assert "location" in result and "start and end ''" in result
    assert "Ask them what time" not in result
