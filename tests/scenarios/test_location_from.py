"""F71b (bug #311): "the same place as my intake on Tuesday" copies that event's location, read
from the calendar (past days too, and further back than the calendar read keeps, from Google),
never guessed. The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

import httpx
import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.google_oauth import FakeGoogle
from tests.scenarios.harness import Scenario
from tests.scenarios.test_calendar_events import dentist, local, on_primary, say, tool_result
from tests.scenarios.test_event_changes import change, tutoring
from tests.scenarios.test_triage import ERIN, link

AMAE = "167 S, San Antonio Rd, STE 2, Los Altos, CA."


@pytest.fixture
async def linked(
    scenario: Scenario, fake_google: FakeGoogle, fake_gcal: FakeGcal, site: httpx.AsyncClient
) -> FakeGcal:
    await link(scenario, site, fake_google, "Erin", ERIN)
    fake_gcal.add_event(
        ERIN, local(10, day=20), local(11, 30, day=20), summary="Amae intake", location=AMAE
    )
    fake_gcal.add_event(ERIN, local(13, day=20), local(14, day=20), summary="Video visit")
    await scenario.run_periodic("calendar.busy")
    return fake_gcal


async def test_bug_311_the_same_place_as_tuesdays_intake(
    scenario: Scenario, linked: FakeGcal
) -> None:
    await tutoring(scenario)
    await say(
        scenario,
        "The location will be the same as my intake that was on Tuesday, October 20th",
        "change_calendar_event",
        change(location_from="intake", location_from_on="2026-10-20"),
    )
    assert f"Changed: Tutor Gabriel (Illems), Thu 22 Oct, 4-4:55 pm (at {AMAE})." in tool_result(
        scenario
    )
    assert on_primary(linked)["Tutor Gabriel (Illems)"]["location"] == AMAE


async def test_a_new_event_at_the_same_place(scenario: Scenario, linked: FakeGcal) -> None:
    await say(
        scenario,
        "Put a follow-up on my calendar next Tuesday at 3, same place as my intake on the 20th",
        "add_calendar_event",
        dentist(
            title="Follow-up", date="2026-10-27", location="", location_from="intake",
            location_from_on="2026-10-20",
        ),
    )  # fmt: skip
    assert on_primary(linked)["Follow-up"]["location"] == AMAE


async def test_without_a_date_it_looks_over_the_kept_weeks(
    scenario: Scenario, linked: FakeGcal
) -> None:
    await tutoring(scenario)
    await say(
        scenario, "Same place as the intake", "change_calendar_event",
        change(location_from="intake"),
    )  # fmt: skip
    assert on_primary(linked)["Tutor Gabriel (Illems)"]["location"] == AMAE


async def test_nothing_by_that_name_lists_the_day(scenario: Scenario, linked: FakeGcal) -> None:
    await tutoring(scenario)
    await say(
        scenario, "Same place as my dentist on Tuesday", "change_calendar_event",
        change(location_from="dentist", location_from_on="2026-10-20"),
    )  # fmt: skip
    said = tool_result(scenario)
    assert 'Nothing called "dentist" on Tue 20 Oct' in said
    assert f"Amae intake (Tue 20 Oct, 10-11:30 am, {AMAE})" in said
    assert "Video visit" in said and "no location" in said
    assert on_primary(linked)["Tutor Gabriel (Illems)"]["location"] == ""


async def test_two_matches_are_listed(scenario: Scenario, linked: FakeGcal) -> None:
    linked.add_event(
        ERIN, local(15, day=20), local(16, day=20), summary="Amae intake, part 2",
        location="Somewhere else",
    )  # fmt: skip
    await scenario.run_periodic("calendar.busy")
    await tutoring(scenario)
    await say(
        scenario, "Same place as the intake on Tuesday", "change_calendar_event",
        change(location_from="intake", location_from_on="2026-10-20"),
    )  # fmt: skip
    said = tool_result(scenario)
    assert 'More than one event on Tue 20 Oct matches "intake"' in said
    assert "Somewhere else" in said
    assert on_primary(linked)["Tutor Gabriel (Illems)"]["location"] == ""


async def test_an_event_without_a_location_changes_nothing(
    scenario: Scenario, linked: FakeGcal
) -> None:
    await tutoring(scenario)
    await say(
        scenario, "Same place as the video visit on Tuesday", "change_calendar_event",
        change(location_from="video visit", location_from_on="2026-10-20"),
    )  # fmt: skip
    assert "has no location on the calendar" in tool_result(scenario)
    assert on_primary(linked)["Tutor Gabriel (Illems)"]["location"] == ""


async def test_location_and_location_from_together(scenario: Scenario, linked: FakeGcal) -> None:
    await tutoring(scenario)
    await say(
        scenario, "Same place as the intake", "change_calendar_event",
        change(location="AMAE, San Antonio Road", location_from="intake"),
    )  # fmt: skip
    assert "Give location or location_from, not both" in tool_result(scenario)
    assert on_primary(linked)["Tutor Gabriel (Illems)"]["location"] == ""


async def test_further_back_than_the_read_keeps_it_asks_google(
    scenario: Scenario, linked: FakeGcal
) -> None:
    linked.add_event(
        ERIN, local(9, day=9), local(10, day=9), summary="Dermatology",
        location="900 Blake Wilbur Dr",
    )  # fmt: skip
    await scenario.run_periodic("calendar.busy")  # keeps from the 14th on
    await tutoring(scenario)
    await say(
        scenario, "Same place as my dermatology on the 9th", "change_calendar_event",
        change(location_from="dermatology", location_from_on="2026-10-09"),
    )  # fmt: skip
    assert on_primary(linked)["Tutor Gabriel (Illems)"]["location"] == "900 Blake Wilbur Dr"
