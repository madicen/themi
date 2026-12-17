"""F67d (Michael in chat, reply 659): "arriving at ~1:30, getting gas on the way", asked at
12:29 pm for an 11 am to 11 pm event that had already started. The event wasn't found, the
drive to its bare address dropped the stop and the arrival, and the model wrote its own
time and Maps link. Wednesday 21 October 2026; home is 12 Main St, Smile Dental 35 min
away."""

from __future__ import annotations

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.travel import FakeTravel
from tests.scenarios.harness import Scenario
from tests.scenarios.test_route_stops import travel
from tests.scenarios.test_travel import HOME, at, local, tool_result
from tests.scenarios.test_travel import ready as ready
from tests.scenarios.test_travel_maps_link import link_buttons, query
from tests.scenarios.test_triage import ERIN

__all__ = ["ready"]

PLAN = "SELECT arrive_early FROM travel_plans"


@pytest.fixture
def fantasie(scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel) -> FakeGcal:
    """A come-and-go event, 11 am to 11 pm at Smile Dental; the Shell on Oak 2 min out of
    the way (4 + 33)."""
    shell = fake_travel.station("Shell", "400 Oak St", 37.705, -122.405, extra=2, brand="Shell")
    fake_travel.leg(HOME, shell, 4)
    fake_travel.leg(shell, "Smile Dental", 33)
    ready.add_event(ERIN, local(11), local(23), summary="A Piano Fantasie",
                    location="Smile Dental")  # fmt: skip
    return ready


async def drive(scenario: Scenario, text: str = "How long is the drive?", **args: str) -> str:
    call = {"event": "", "address": "", "from": "", **args}
    scenario.primary.queue_tool_call("drive_time", call)
    scenario.primary.queue_text("OK.")
    await scenario.say("Erin", text)
    return tool_result(scenario)


def piano(texts: list[str]) -> list[str]:
    return [t for t in texts if "Piano" in t]


async def test_a_late_arrival_asked_after_the_start_is_kept(
    scenario: Scenario, fantasie: FakeGcal
) -> None:
    """The 11 am heads-up already went (as on the Pi); the 1:30 pm one comes too."""
    assert len(piano(await at(scenario, 10, 30))) == 1
    await at(scenario, 12, 15)
    result = await drive(scenario, event="A Piano Fantasie", arrive_by="13:30")
    assert "No upcoming event" not in result
    assert (
        '"A Piano Fantasie" at 11 am, there around 1:30 pm: about 35 min with traffic. Leave '
        "around 12:55 pm; start getting ready around 12:40 pm." in result
    )
    assert scenario.app.db.scalar(PLAN) == -150
    assert len(piano(await at(scenario, 12, 30))) == 1
    assert piano(await at(scenario, 12, 40))[-1] == (
        '"A Piano Fantasie" at 11 am, there around 1:30 pm, about 35 min with traffic: leave '
        "around 12:55 pm."
    )


async def test_gas_on_the_way_after_the_start_is_kept_and_in_maps(
    scenario: Scenario, fantasie: FakeGcal
) -> None:
    await at(scenario, 12, 10)
    result = await drive(scenario, event="A Piano Fantasie", arrive_by="13:30", stop="gas")
    assert "Gas at the Shell, 400 Oak St on the way" in result
    assert "plus gas at the Shell on Oak St. Leave around 12:43 pm" in result
    assert scenario.app.db.scalar(PLAN) == -150
    sent = piano(await at(scenario, 12, 30))
    assert sent == [
        '"A Piano Fantasie" at 11 am, there around 1:30 pm, about 37 min with traffic plus gas '
        "at the Shell on Oak St: leave around 12:43 pm, so start getting ready now."
    ]
    assert scenario.inbox("Erin")[-1] == "Smile Dental"
    (button,) = link_buttons(scenario)
    (waypoint,) = query(button["url"])["waypoints"]
    assert waypoint.startswith("Shell, 400 Oak St")


async def test_under_way_with_no_arrival_it_asks_when(
    scenario: Scenario, fantasie: FakeGcal
) -> None:
    await at(scenario, 12, 15)
    result = await drive(scenario, event="A Piano Fantasie")
    assert "It started at 11 am and runs to 11 pm" in result
    assert "leave now" not in result.lower()
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM travel_plans") == 0


async def test_a_short_event_under_way_isnt_found(scenario: Scenario, fantasie: FakeGcal) -> None:
    fantasie.add_event(ERIN, local(13), local(14), summary="ND psych in person",
                       location="Smile Dental")  # fmt: skip
    await at(scenario, 13, 15)
    # F101c: said as started (no leave time), rather than as no event at all
    assert "started at 1 pm, so there's no leave time" in await drive(scenario, event="ND psych")


async def test_the_address_of_todays_event_is_that_event(
    scenario: Scenario, fantasie: FakeGcal
) -> None:
    """Reply 659's second try: the address alone, with the arrival and the stop."""
    await at(scenario, 12, 15)
    result = await drive(scenario, address="Smile Dental", arrive_by="13:30")
    assert "there around 1:30 pm" in result
    assert scenario.app.db.scalar(PLAN) == -150


async def test_an_address_with_an_arrival_and_no_event_says_what_isnt_kept(
    scenario: Scenario, fantasie: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.place("9 Pine St, Springfield", 37.72, -122.42)
    await at(scenario, 12, 15)
    result = await drive(scenario, address="9 Pine St, Springfield", stop="gas",
                         arrive_by="17:00")  # fmt: skip
    assert "only kept for an event" in result
    assert "leaving now" not in result
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM travel_plans") == 0


async def test_add_calendar_events_late_arrival_agrees(
    scenario: Scenario, fantasie: FakeGcal
) -> None:
    from datetime import datetime

    hub = travel(scenario)
    start, end = datetime.fromisoformat(local(11)), datetime.fromisoformat(local(23))
    early = hub.keep_arrival(scenario.member("Erin"), "Garden party", start, "13:30", end)
    assert early == -150


async def test_the_model_never_writes_a_maps_link(scenario: Scenario, fantasie: FakeGcal) -> None:
    await at(scenario, 12, 15)
    scenario.primary.queue_tool_call(
        "drive_time", {"event": "A Piano Fantasie", "address": "", "from": "", "arrive_by": "13:30"}
    )
    scenario.primary.queue_text(
        "You're set.\n\nhttps://maps.google.com/?q=Smile+Dental\n"
        "Or: https://www.google.com/maps/dir/?api=1&destination=Smile+Dental"
    )
    replies = await scenario.say("Erin", "I'll get there around 1:30")
    text = "\n".join(replies)
    assert "maps.google" not in text and "google.com/maps" not in text
    assert "You're set." in text
