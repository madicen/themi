"""F71c (bug #311, reply 676): "I'm talking about AMAE intake" named the event whose place
Michael wanted; Themi renamed his appointment to it and saved "AMAE" as a bare street. A
change keeps the title unless they ask for a rename, and a place is saved only when they ask.
The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.google_oauth import FakeGoogle
from tests.scenarios.harness import Scenario
from tests.scenarios.test_calendar_events import local, on_primary, say, tool_result
from tests.scenarios.test_event_changes import change, tutoring
from tests.scenarios.test_triage import ERIN, link
from themi.core import keys

AMAE = "167 S, San Antonio Rd, STE 2, Los Altos, CA."
REPLY_676 = (
    "No, it was not a video visit. I'm talking about AMAE intake. It was on San Antonio Road. "
    "That's the location I want."
)


@pytest.fixture
async def linked(
    scenario: Scenario, fake_google: FakeGoogle, fake_gcal: FakeGcal, site: httpx.AsyncClient
) -> FakeGcal:
    await link(scenario, site, fake_google, "Erin", ERIN)
    fake_gcal.add_event(
        ERIN, local(10, day=20), local(11, 30, day=20), summary="Amae intake", location=AMAE
    )
    await scenario.run_periodic("calendar.busy")
    return fake_gcal


def place(**changes: Any) -> dict[str, Any]:
    return {
        "name": "AMAE",
        "address": "San Antonio Road",
        "aliases": "",
        "note": "",
        "hours": "",
        "arrive_early_minutes": 0,
        "about": "personal",
    } | changes


def places(scenario: Scenario) -> list[tuple[str, str, str]]:
    return [
        (r["name"], r["address"], r["aliases"])
        for r in scenario.app.db.query("SELECT name, address, aliases FROM places")
    ]


async def test_a_new_title_that_is_another_events_is_declined(
    scenario: Scenario, linked: FakeGcal
) -> None:
    await tutoring(scenario)
    await say(scenario, REPLY_676, "change_calendar_event", change(title="AMAE intake"))
    said = tool_result(scenario)
    assert "Amae intake is another event's title, so the title stays" in said
    assert "location_from" in said
    assert "Tutor Gabriel (Illems)" in on_primary(linked)


async def test_asked_for_a_rename_it_goes_through(scenario: Scenario, linked: FakeGcal) -> None:
    await tutoring(scenario)
    await say(
        scenario, "Rename tutoring to Amae intake", "change_calendar_event",
        change(title="Amae intake"),
    )  # fmt: skip
    assert "Amae intake" in on_primary(linked)
    assert "Tutor Gabriel (Illems)" not in on_primary(linked)


async def test_a_title_no_other_event_has_still_changes(
    scenario: Scenario, linked: FakeGcal
) -> None:
    await tutoring(scenario)
    await say(
        scenario, "It's Gabriel's math session", "change_calendar_event",
        change(title="Gabriel math session"),
    )  # fmt: skip
    assert "Gabriel math session" in on_primary(linked)


async def test_a_place_they_didnt_ask_to_save_isnt_saved(scenario: Scenario) -> None:
    await say(scenario, REPLY_676, "remember_place", place(address=AMAE))
    assert "They didn't ask to save a place" in tool_result(scenario)
    assert places(scenario) == []


async def test_a_street_is_not_a_place(scenario: Scenario) -> None:
    await say(scenario, "Remember AMAE is on San Antonio Road", "remember_place", place())
    assert "San Antonio Road is a street, not a place" in tool_result(scenario)
    assert places(scenario) == []


async def test_aliases_as_a_list_are_saved(scenario: Scenario) -> None:
    await say(
        scenario, f"Remember AMAE is at {AMAE}", "remember_place",
        place(address=AMAE, aliases=["Amae Health", "the clinic"]),
    )  # fmt: skip
    assert places(scenario) == [("AMAE", AMAE, "Amae Health, the clinic")]


async def test_reply_676_keeps_the_title_and_saves_no_place(
    scenario: Scenario, linked: FakeGcal
) -> None:
    await tutoring(scenario)
    scenario.primary.queue_tool_call("change_calendar_event", change(title="AMAE intake"))
    scenario.primary.queue_tool_call("remember_place", place(aliases=["AMAE"]))
    scenario.primary.queue_text("OK.")
    await scenario.say("Erin", REPLY_676)
    assert "Tutor Gabriel (Illems)" in on_primary(linked)
    assert places(scenario) == []
    assert scenario.app.services.maybe(keys.memory) is not None
