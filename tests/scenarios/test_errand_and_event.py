"""F109a (Michael's bug #362, 21 Dec): "I need to go to the clinic at 11:30 today. And before
then I need to drop the kid off at the in-laws" is two events, the errand timed from the
other, even while that one's card still waits for a yes. An event is never put before
itself. The day is Wednesday 21 October 2026, from 9 am; home is 12 Main St."""

from __future__ import annotations

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.travel import FakeTravel
from tests.scenarios.harness import Scenario
from tests.scenarios.test_calendar_events import on_primary
from tests.scenarios.test_travel import HOME, IN_LAWS, local, ready, remember, tool_result
from tests.scenarios.test_triage import ERIN
from themi_google.events import before_hours

__all__ = ["ready"]  # the fixture

CLINIC = "555 Showers Dr"
BOTH = (
    "I need to go to the clinic at 11:30 today. And before then I need to drop the kid off at "
    "the in-laws"
)
DROP = "Kid to the in-laws"


@pytest.fixture
async def drives(scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel) -> FakeGcal:
    fake_travel.place(IN_LAWS, 37.75, -122.45)
    fake_travel.place(CLINIC, 37.72, -122.43)
    remember(scenario, f"Husband's parents live at {IN_LAWS}.")
    fake_travel.leg(HOME, IN_LAWS, 8)
    fake_travel.leg(IN_LAWS, CLINIC, 15)
    return ready


def add(title: str, location: str, start: str = "", end: str = "", before: str = "") -> dict:
    return {"title": title, "date": "2026-10-21", "start": start, "end": end,
            "location": location, "calendar": "mine", "before": before}  # fmt: skip


def move(event: str, before: str, start: str = "") -> dict:
    return {"event": event, "on": "2026-10-21", "calendar": "mine", "date": "", "start": start,
            "end": "", "location": "", "title": "", "notes": "", "notes_mode": "",
            "before": before}  # fmt: skip


async def both(scenario: Scenario) -> list[str]:
    scenario.primary.queue_tool_calls(
        [
            ("add_calendar_event", add("Clinic", CLINIC, "11:30"), None),
            ("add_calendar_event", add(DROP, IN_LAWS, before="Clinic"), None),
        ]
    )
    scenario.primary.queue_text("Both are waiting for a yes.")
    return await scenario.say("Erin", BOTH)


def cards(scenario: Scenario) -> dict[str, str]:
    rows = scenario.app.db.query(
        "SELECT summary, status FROM pending_actions WHERE executor = 'calendar.add_event'"
    )
    return {r["summary"].split(",")[0]: r["status"] for r in rows}


async def test_the_errand_is_timed_from_the_card_still_waiting(
    scenario: Scenario, drives: FakeGcal
) -> None:
    said = " ".join(await both(scenario))
    assert cards(scenario) == {"Clinic": "pending", DROP: "pending"}
    assert "Kid to the in-laws, Wed 21 Oct, 11-11:15 am" in said
    assert "leave there around 11:15 am for Clinic at 11:30 am" in said


async def test_saying_no_to_the_event_takes_the_errand_back(
    scenario: Scenario, drives: FakeGcal
) -> None:
    await both(scenario)
    clinic = scenario.app.db.scalar("SELECT id FROM pending_actions WHERE summary LIKE 'Clinic%'")
    from themi.autonomy import Decision

    erin = scenario.app.services.store.list_members()[0]
    await scenario.app.services.autonomy.resolve(clinic, Decision.DECLINE, by=erin)
    assert cards(scenario) == {"Clinic": "declined", DROP: "declined"}
    assert any("timed from Clinic" in e["text"] for e in scenario.edits("Erin"))


async def test_a_new_time_for_the_event_says_the_errand_is_off(
    scenario: Scenario, drives: FakeGcal
) -> None:
    await both(scenario)
    scenario.primary.queue_tool_call("add_calendar_event", add("Clinic", CLINIC, "12:30"))
    scenario.primary.queue_text("Changed.")
    said = " ".join(await scenario.say("Erin", "Sorry, the clinic is at 12:30"))
    assert f'"{DROP}" is off too: its time came from it.' in said
    assert cards(scenario)[DROP] == "declined"


async def test_before_on_the_event_itself_is_refused_not_dropped(
    scenario: Scenario, drives: FakeGcal
) -> None:
    """The first message's real call: the errand's words in `before`, on the appointment."""
    scenario.primary.queue_tool_call(
        "add_calendar_event",
        add("Clinic", CLINIC, "11:30", before="drop the kid off at the in-laws"),
    )
    scenario.primary.queue_text("One moment.")
    await scenario.say("Erin", BOTH)
    result = tool_result(scenario)
    assert "before belongs on the errand" in result and 'before = "Clinic"' in result
    assert cards(scenario) == {}


async def test_an_event_is_never_moved_before_itself(scenario: Scenario, drives: FakeGcal) -> None:
    drives.add_event(ERIN, local(11, 30), local(12, 30), summary="Clinic", location=CLINIC)
    await scenario.run_periodic("calendar.busy")
    for start in ("", "11:30"):
        scenario.primary.queue_tool_call("change_calendar_event", move("Clinic", "Clinic", start))
        scenario.primary.queue_text("One moment.")
        await scenario.say("Erin", "And before that, I need to drop the kid off at the in-laws")
        result = tool_result(scenario)
        assert "can't come before itself" in result and 'before = "Clinic"' in result
        assert result.count("Nothing was changed.") == 1
    assert on_primary(drives)["Clinic"]["start"]["dateTime"] == local(11, 30)
    scenario.primary.queue_tool_call(
        "add_calendar_event", add("Clinic", CLINIC, "11:30", before="Clinic")
    )
    scenario.primary.queue_text("One moment.")
    await scenario.say("Erin", BOTH)
    assert "can't come before itself" in tool_result(scenario)


async def test_an_event_that_comes_first_is_not_a_before(
    scenario: Scenario, drives: FakeGcal
) -> None:
    """Reply 797: 12:30 was read as half past midnight."""
    drives.add_event(ERIN, local(11), local(11, 15), summary=DROP, location=IN_LAWS)
    await scenario.run_periodic("calendar.busy")
    scenario.primary.queue_tool_call(
        "add_calendar_event", add("Clinic", CLINIC, "11:30", "12:30", before=DROP)
    )
    scenario.primary.queue_text("One moment.")
    await scenario.say("Erin", BOTH)
    result = tool_result(scenario)
    assert "00:30" not in result
    assert f"{DROP} is at 11:00 am, which is before 11:30 am" in result


def test_the_two_times_are_read_together() -> None:
    from datetime import datetime
    from zoneinfo import ZoneInfo

    zone = ZoneInfo("America/Los_Angeles")
    eleven, two = (datetime(2026, 10, 21, h, tzinfo=zone) for h in (11, 14))
    assert before_hours("11:30", "12:30", eleven) == ("11:30", "12:30")
    assert before_hours("1:35", "1:50", two) == ("13:35", "13:50")
    assert before_hours("12:45", "1:15", two) == ("12:45", "13:15")
    assert before_hours("1:45", "2:15", two) == ("13:45", "14:15")
    assert before_hours("1:30", "", two) == ("13:30", "")
