"""F108: "I'm leaving to get our kid now" is We're off: no getting-ready card on the wall and
no "leave around" message after it. On 20 Dec Themi took it for a question about the drive,
kept nothing, and both came seven minutes later. Wednesday 21 October 2026; Erin's dentist is
at 3 pm, 35 min away: getting ready from 2:10, leave by 2:25."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.travel import FakeTravel
from tests.scenarios.harness import Scenario
from tests.scenarios.test_route_stops import family_calendar
from tests.scenarios.test_travel import at, local, tool_result
from tests.scenarios.test_travel import ready as ready
from tests.scenarios.test_triage import ERIN
from themi import clock
from themi.accounts import Member
from themi.core.calendar_view import Entry
from themi_google import keys
from themi_google.travel import TravelHeadsUps

__all__ = ["ready"]


def travel(scenario: Scenario) -> TravelHeadsUps:
    return scenario.app.services.get(keys.travel)


def on_the_card(scenario: Scenario) -> list[tuple[str, ...]]:
    return [found.names for found in travel(scenario).leavings(clock.now())]


def dentist(gcal: FakeGcal, hour: int = 15) -> None:
    gcal.add_event(ERIN, local(hour), local(hour + 1), summary="Dentist", location="Smile Dental")


async def leave(scenario: Scenario, text: str = "I'm leaving now", **args: str) -> str:
    scenario.primary.queue_tool_call("say_leaving", {"event": "", "who": "me", **args})
    scenario.primary.queue_text("Safe drive.")
    await scenario.say("Erin", text)
    return tool_result(scenario)


async def test_leaving_before_the_heads_up_means_none_comes(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    dentist(ready)
    assert await at(scenario, 14) == []
    result = await leave(scenario, "I'm leaving for the dentist now", event="dentist")
    assert "Dentist at 3 pm" in result and "about 35 min with traffic" in result
    assert await at(scenario, 14, 10) == []
    assert await at(scenario, 14, 30) == []
    assert on_the_card(scenario) == []


async def test_leaving_takes_off_the_card_and_the_message_still_held(
    scenario: Scenario, ready: FakeGcal
) -> None:
    dentist(ready)
    await at(scenario, 14, 6)  # worked out, and held till 2:10
    assert on_the_card(scenario) == [("Erin",)]
    held = "SELECT COUNT(*) FROM outbox WHERE status = 'queued' AND kind LIKE 'travel%'"
    assert scenario.app.db.scalar(held) == 2
    await leave(scenario)
    assert scenario.app.db.scalar(held) == 0
    assert on_the_card(scenario) == []
    await at(scenario, 14, 12)
    assert not [t for t in scenario.inbox("Erin") if t.startswith('"Dentist" at 3 pm')]


async def test_leaving_with_no_event_soon_changes_nothing(
    scenario: Scenario, ready: FakeGcal
) -> None:
    """ "I'm leaving for the shop" at 9:30 isn't leaving for a 3 pm dentist."""
    dentist(ready)
    await at(scenario, 9, 30)
    result = await leave(scenario)
    assert "nothing was changed" in result
    assert len(await at(scenario, 14, 10)) == 1


async def test_words_that_match_nothing_name_what_is_soon(
    scenario: Scenario, ready: FakeGcal
) -> None:
    dentist(ready)
    await at(scenario, 14)
    result = await leave(scenario, event="get our kid")
    assert "Dentist at 3 pm" in result and "Nothing was changed" in result
    assert len(await at(scenario, 14, 10)) == 1


async def test_not_left_after_all_brings_it_back(scenario: Scenario, ready: FakeGcal) -> None:
    dentist(ready)
    await at(scenario, 14)
    await leave(scenario)
    result = await leave(scenario, "Scratch that, I haven't left yet", who="not_yet")
    assert "reminder is back" in result
    assert len(await at(scenario, 14, 10)) == 1
    assert on_the_card(scenario) == [("Erin",)]


async def test_a_stop_asked_for_on_the_way_brings_no_new_heads_up(
    scenario: Scenario, ready: FakeGcal
) -> None:
    dentist(ready)
    await at(scenario, 14)
    await leave(scenario)
    member = scenario.member("Erin")
    found = travel(scenario).next_event(member, "dentist")
    assert found is not None
    travel(scenario).save_stop(member, found[1], None)
    assert await at(scenario, 14, 15) == []


async def test_when_do_i_leave_says_they_have(scenario: Scenario, ready: FakeGcal) -> None:
    dentist(ready)
    await at(scenario, 14)
    await leave(scenario)
    erin = scenario.member("Erin")
    assert (await travel(scenario).leave_today(erin, erin)).startswith("You left at 2 pm for")


@pytest.fixture
def shared(scenario: Scenario, ready: FakeGcal, monkeypatch: pytest.MonkeyPatch) -> FakeGcal:
    """A dentist on the family calendar, so on both of theirs."""
    calendar = family_calendar(scenario)
    dentist(ready)
    reader = scenario.app.services.get(keys.calendars)
    entries, erin = reader.entries, scenario.member("Erin")

    def both(member: Member, start: datetime, end: datetime) -> list[Entry]:
        return [
            replace(e, member_id=member.id, calendar_id=calendar) for e in entries(erin, start, end)
        ]

    monkeypatch.setattr(reader, "entries", both)
    return ready


async def test_im_leaving_is_only_them_on_a_shared_event(
    scenario: Scenario, shared: FakeGcal
) -> None:
    await at(scenario, 14, 10)
    assert on_the_card(scenario) == [("Erin", "Husband")]
    result = await leave(scenario)
    assert on_the_card(scenario) == [("Husband",)]
    assert "Husband's reminder and the wall's card stay" in result


async def test_were_leaving_is_everyone_going(scenario: Scenario, shared: FakeGcal) -> None:
    await at(scenario, 14)
    await leave(scenario, "We're heading out", who="everyone")
    assert await at(scenario, 14, 10) == []
    assert on_the_card(scenario) == []
