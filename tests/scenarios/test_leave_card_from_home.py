"""F110b (replies 804-808, 22 Dec): the drop-off at the in-laws was 2-2:30 and AMAE at 3, so AMAE's
heads-up was worked out from the drop-off and the wall had no card for it. They'd come home first.
"We're leaving from home and going directly to AMAE" changed nothing, and "Make sure the departure
card is shown on the wall" became a draft rule. Both now put the card on the wall, from home.
Wednesday 21 October 2026; home is 12 Main St."""

from __future__ import annotations

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.travel import FakeTravel
from tests.scenarios.harness import Scenario
from tests.scenarios.test_errand_and_event import CLINIC, DROP
from tests.scenarios.test_leaving_now import on_the_card, travel
from tests.scenarios.test_travel import HOME, IN_LAWS, at, local, remember, tool_result
from tests.scenarios.test_travel import ready as ready
from tests.scenarios.test_triage import ERIN
from themi import clock
from themi_home.wall_alerts import leave_state

__all__ = ["ready"]


@pytest.fixture
async def chained(scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel) -> FakeGcal:
    """The drop-off 2-2:30, the clinic at 3: 15 min from the in-laws, 12 from home."""
    fake_travel.place(IN_LAWS, 37.75, -122.45)
    fake_travel.place(CLINIC, 37.72, -122.43)
    remember(scenario, f"Husband's parents live at {IN_LAWS}.")
    fake_travel.leg(HOME, IN_LAWS, 8)
    fake_travel.leg(IN_LAWS, CLINIC, 15)
    fake_travel.leg(HOME, CLINIC, 12)
    ready.add_event(ERIN, local(14), local(14, 30), summary=DROP, location=IN_LAWS)
    ready.add_event(ERIN, local(15), local(16), summary="Clinic", location=CLINIC)
    await at(scenario, 14, 24)  # the clinic's heads-up, from the drop-off
    assert on_the_card(scenario) == []
    return ready


async def test_leaving_from_home_puts_the_card_on_the_wall(
    scenario: Scenario, chained: FakeGcal
) -> None:
    scenario.primary.queue_tool_call(
        "drive_time",
        {"event": "Clinic", "from": "home", "whose": "me", "arrive_by": "", "address": "",
         "stop": "", "options": False},
    )  # fmt: skip
    scenario.primary.queue_text("Got it.")
    await scenario.say("Erin", "We're leaving from home and going directly to the clinic")
    assert "getting ready around 2:33 pm" in tool_result(scenario)
    await at(scenario, 14, 34)  # with the new heads-up, when getting ready starts
    assert on_the_card(scenario) == [("Erin",)]
    card = travel(scenario).leavings(clock.now())[0]
    assert card.drive_minutes == 12


async def test_show_the_card_puts_it_on_the_wall_at_once(
    scenario: Scenario, chained: FakeGcal
) -> None:
    scenario.primary.queue_tool_call("show_leave_card", {"event": ""})
    scenario.primary.queue_text("It's up.")
    await scenario.say("Erin", "Make sure the departure card is shown on the wall")
    result = tool_result(scenario)
    assert on_the_card(scenario) == [("Erin",)]
    assert "Clinic" in result and "on the wall" in result
    card = travel(scenario).leavings(clock.now())[0]
    assert card.drive_minutes == 12
    assert leave_state(card, clock.now()) == "ready"  # drawn now, counting down to leave-by
    sent = [t for t in scenario.inbox("Erin") if t.startswith('"Clinic" at 3 pm')]
    assert len(sent) == 1


async def test_a_card_already_up_is_said(scenario: Scenario, chained: FakeGcal) -> None:
    for _ in range(2):
        scenario.primary.queue_tool_call("show_leave_card", {"event": "clinic"})
        scenario.primary.queue_text("It's up.")
        await scenario.say("Erin", "Show the leave card for the clinic")
    assert "already on the wall" in tool_result(scenario)
    assert on_the_card(scenario) == [("Erin",)]


async def test_with_nothing_to_leave_for_nothing_changes(
    scenario: Scenario, ready: FakeGcal
) -> None:
    scenario.primary.queue_tool_call("show_leave_card", {"event": ""})
    scenario.primary.queue_text("Nothing soon.")
    await scenario.say("Erin", "Make sure the departure card is shown on the wall")
    assert "nothing was changed" in tool_result(scenario)
