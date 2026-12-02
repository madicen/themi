"""F71e (Michael's idea, 2 Dec: "If we say 'remember the location of the Dec 1 appointment as
AMAE' it should be able to begin building that place in memory"): remember_place takes the
place of an event they name, with the fuller address from its notes when they have one, and
hands the notes back as data so Themi can offer, once, to keep what helps. Nothing from the
notes is saved without their yes. The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.google_oauth import FakeGoogle
from tests.scenarios.harness import Scenario
from tests.scenarios.test_calendar_events import local, say, tool_result
from tests.scenarios.test_triage import ERIN, link
from themi.core import keys
from themi.standard.memory import fuller_address

LOCATION = "167 S, San Antonio Rd, STE 2, Los Altos, CA."
FULL = "167 S San Antonio Rd #2, Los Altos, CA 94022"
ENTRANCE = (
    "Enter the building from the street side main entrance. Our doors are immediately to the "
    "right of the main entrance."
)
NOTES = (
    f"650-422-7475\nAmae Health Los Altos\n{FULL}, USA\nThere is parking available onsite.\n"
    f"{ENTRANCE}\nPlease bring: Your photo ID and insurance card."
)
ASKED = "Remember the location of the Oct 20 appointment as AMAE"


@pytest.fixture
async def linked(
    scenario: Scenario, fake_google: FakeGoogle, fake_gcal: FakeGcal, site: httpx.AsyncClient
) -> FakeGcal:
    await link(scenario, site, fake_google, "Erin", ERIN)
    fake_gcal.add_event(
        ERIN, local(10, day=20), local(11, 30, day=20), summary="Amae intake",
        location=LOCATION, description=NOTES,
    )  # fmt: skip
    fake_gcal.add_event(ERIN, local(13, day=20), local(14, day=20), summary="Video visit")
    await scenario.run_periodic("calendar.busy")
    return fake_gcal


def place(**changes: Any) -> dict[str, Any]:
    return {
        "name": "AMAE",
        "address": "",
        "aliases": "",
        "note": "",
        "hours": "",
        "arrive_early_minutes": 0,
        "about": "personal",
        "address_from": "intake",
        "address_from_on": "2026-10-20",
    } | changes


def places(scenario: Scenario) -> list[tuple[str, str, str]]:
    return [
        (r["name"], r["address"], r["note"])
        for r in scenario.app.db.query("SELECT name, address, note FROM places")
    ]


def test_the_fuller_address_comes_from_the_notes() -> None:
    assert fuller_address(LOCATION, NOTES) == FULL
    assert fuller_address(LOCATION, "Parking out back") == LOCATION
    assert fuller_address(LOCATION, "1 Main St, Los Altos, CA 94022") == LOCATION  # another
    assert fuller_address("The clinic", NOTES) == "The clinic"  # no number to match


async def test_the_place_starts_from_the_event_and_offers_its_notes(
    scenario: Scenario, linked: FakeGcal
) -> None:
    await say(scenario, ASKED, "remember_place", place())
    said = tool_result(scenario)
    assert said.startswith(f"Remembered. Place: AMAE means {FULL}.")
    assert '<data source="calendar event notes">' in said and ENTRANCE in said
    assert "Offer once" in said and "set_place_parking" in said
    assert places(scenario) == [("AMAE", FULL, "")]  # nothing from the notes yet


async def test_without_a_fuller_address_the_events_location_is_kept(
    scenario: Scenario, linked: FakeGcal
) -> None:
    linked.add_event(
        ERIN, local(15, day=19), local(16, day=19), summary="Dentist",
        location="Smile Dental, 2 Main St",
    )  # fmt: skip
    await scenario.run_periodic("calendar.busy")
    await say(
        scenario, "Remember where Monday's dentist was as the dentist", "remember_place",
        place(name="the dentist", address_from="dentist", address_from_on="2026-10-19"),
    )  # fmt: skip
    assert places(scenario) == [("the dentist", "Smile Dental, 2 Main St", "")]
    assert "<data" not in tool_result(scenario)  # no notes, no offer


async def test_nothing_by_that_name_saves_nothing(scenario: Scenario, linked: FakeGcal) -> None:
    await say(scenario, ASKED, "remember_place", place(address_from="dermatology"))
    said = tool_result(scenario)
    assert 'Nothing called "dermatology" on Tue 20 Oct' in said and "Amae intake" in said
    assert places(scenario) == []


async def test_an_event_without_a_location_saves_nothing(
    scenario: Scenario, linked: FakeGcal
) -> None:
    await say(scenario, ASKED, "remember_place", place(address_from="video visit"))
    assert "has no location on the calendar" in tool_result(scenario)
    assert places(scenario) == []


async def test_address_and_address_from_together(scenario: Scenario, linked: FakeGcal) -> None:
    await say(scenario, ASKED, "remember_place", place(address=FULL))
    assert "Give address or address_from, not both" in tool_result(scenario)
    assert places(scenario) == []


async def test_it_corrects_a_place_saved_as_a_street(scenario: Scenario, linked: FakeGcal) -> None:
    """Place 3 on the Pi: "AMAE" was saved as "San Antonio Road" (bug #311)."""
    memory = scenario.app.services.maybe(keys.memory)
    assert memory is not None
    memory.places.save(scenario.member("Erin"), "AMAE", "San Antonio Road", scope="member")
    await say(scenario, ASKED, "remember_place", place())
    assert places(scenario) == [("AMAE", FULL, "")]


async def test_yes_keeps_how_to_get_in_and_drives_go_there(
    scenario: Scenario, linked: FakeGcal
) -> None:
    await say(scenario, ASKED, "remember_place", place())
    await say(
        scenario, "Yes, keep how to get in", "remember_place",
        place(address=FULL, address_from="", address_from_on="", note=ENTRANCE),
    )  # fmt: skip
    assert places(scenario) == [("AMAE", FULL, ENTRANCE)]
    memory = scenario.app.services.maybe(keys.memory)
    assert memory is not None
    found = memory.places.find(scenario.member("Erin"), "AMAE")  # what drive times look up
    assert found is not None and found.address == FULL
