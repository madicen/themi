"""F109b (bug #362): two saved places were called AMAE, and the one with only a street won, so
Themi looked for the business nearest home called "San Antonio Road". One name is one place,
and a full address always wins over a street. The day is Wednesday 21 October 2026."""

from __future__ import annotations

import httpx
import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.travel import FakeTravel
from tests.fixtures.web import flash, sign_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_saved_places import memory
from tests.scenarios.test_travel import ready, tool_result
from themi.standard.places import NameTaken

__all__ = ["ready"]

STREET, FULL = "San Antonio Road", "167 S San Antonio Rd #2, Los Altos, CA 94022"
OTHER = "9 Elm St, Springfield, CA 94000"


def old_pair(scenario: Scenario) -> None:
    """As the Pi had them: saved before `save` looked at the other scope."""
    for scope, member, address in (("member", 1, STREET), ("family", None, FULL)):
        scenario.app.db.execute(
            "INSERT INTO places (scope, member_id, name, aliases, address, note, arrive_early, "
            "hours, created_by, created_at, updated_at, early_check) "
            "VALUES (?, ?, 'Clinic', '', ?, '', 0, '', 1, '2026-10-01', '2026-10-01', 'done')",
            (scope, member, address),
        )


def event(scenario: Scenario, location: str = "Clinic") -> None:
    scenario.primary.queue_tool_call(
        "add_calendar_event",
        {"title": "Intake", "date": "2026-10-21", "start": "11:30", "end": "",
         "location": location, "calendar": "mine"},
    )  # fmt: skip
    scenario.primary.queue_text("There's a card.")


async def test_the_full_address_wins_over_a_street(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    old_pair(scenario)
    event(scenario)
    said = " ".join(await scenario.say("Erin", "I have the intake at the clinic at 11:30"))
    assert FULL in said
    assert fake_travel.count("near") == 0


async def test_a_place_with_only_a_street_is_never_searched_for_and_is_asked_about(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    old_pair(scenario)
    scenario.app.db.execute("DELETE FROM places WHERE scope = 'family'")
    event(scenario)
    said = " ".join(await scenario.say("Erin", "I have the intake at the clinic at 11:30"))
    assert "(at Clinic)" in said
    assert f"All I have for Clinic is a street ({STREET}). What's its address?" in said
    assert fake_travel.count("near") == 0


async def test_saving_it_again_replaces_the_street_in_either_scope(scenario: Scenario) -> None:
    places, erin = memory(scenario).places, scenario.member("Erin")
    places.save(erin, "Clinic", STREET, scope="member", note="Door code at the desk")
    saved = places.save(erin, "clinic", FULL, scope="family")
    assert [p.id for p in places.visible(erin)] == [saved.id]
    assert (saved.scope, saved.address, saved.note) == ("family", FULL, "Door code at the desk")


@pytest.mark.parametrize(("first", "second"), [("member", "family"), ("family", "member")])
async def test_two_real_addresses_are_asked_about(
    scenario: Scenario, first: str, second: str
) -> None:
    places, erin = memory(scenario).places, scenario.member("Erin")
    places.save(erin, "Clinic", FULL, scope=first)  # type: ignore[arg-type]
    with pytest.raises(NameTaken):
        places.save(erin, "Clinic", OTHER, scope=second)  # type: ignore[arg-type]
    with pytest.raises(NameTaken):  # a street doesn't take a full address's name
        places.save(erin, "Clinic", STREET, scope=second)  # type: ignore[arg-type]
    assert places.save(erin, "Clinic", FULL, scope=second).address == FULL  # type: ignore[arg-type]
    scenario.primary.queue_tool_call(
        "remember_place",
        {"name": "Clinic", "address": OTHER, "aliases": "", "note": "", "hours": "",
         "arrive_early_minutes": 0, "about": "personal"},
    )  # fmt: skip
    places.db.execute("DELETE FROM places WHERE scope = 'member'")
    if first == "member":
        places.save(erin, "Clinic", FULL, scope="family")
    scenario.primary.queue_text("Which one is the clinic?")
    await scenario.say("Erin", f"Remember the clinic's address is {OTHER}")
    result = tool_result(scenario)
    assert FULL in result and "Ask which one" in result
    assert [p.address for p in places.visible(erin)] == [FULL]


async def test_the_page_says_theres_one_already_and_marks_a_street(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    places, erin = memory(scenario).places, scenario.member("Erin")
    kept = places.save(erin, "Clinic", FULL, scope="family")
    places.save(erin, "Gym", STREET, scope="family")
    csrf = await sign_in(scenario, site, "Erin")
    form = {"csrf": csrf, "name": "Clinic", "address": OTHER, "about": "personal"}
    answer = await site.post("/places/new", data=form)
    assert answer.headers["location"] == f"/knowledge?tab=places#place-{kept.id}"  # WS12
    page = await flash(site, "/knowledge")
    assert "already a place called Clinic: change that one, below" in page
    assert page.count("Only a street so far") == 1
