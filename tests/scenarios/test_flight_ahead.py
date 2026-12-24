"""F112a-c (bug #367): "Mom flies out on the 5th of January on flight UA 2199. We'll need to drop
her off." Twelve days off, on a number that flies Los Angeles to San Francisco, then San
Francisco to Denver, with Gmail's event for it on the family calendar. Here it's 21 October 2026,
and she flies on 3 November, after the clocks change on the 1st."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from tests.fakes.flights import FakeFlights
from tests.fakes.gcal_api import FakeGcal
from tests.fakes.travel import FakeTravel
from tests.scenarios.harness import Scenario
from tests.scenarios.test_flight_pickup import to
from tests.scenarios.test_flights import flights, follow
from tests.scenarios.test_travel import ERIN, PACIFIC
from tests.scenarios.test_travel import ready as ready
from themi.core.agent import NOT_CHECKED_TEXT
from themi_home.flight_times import AIRPORTS

__all__ = ["ready"]
SAID = "Mom flies out on the 3rd of November on flight UA 2199. We'll need to drop her off."


def at(hour: int, minute: int = 0, *, month: int = 10, day: int = 21) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=PACIFIC)


@pytest.fixture
def two_legs(fake_flights: FakeFlights, fake_travel: FakeTravel) -> FakeFlights:
    """Today's nearest UA 2199 is the Los Angeles one, as it was for Michael."""
    fake_travel.place(AIRPORTS["SFO"].departures_curb, 37.6155, -122.3900)
    fake_flights.set("UA2199", dep="LAX", arr="SFO", leaves=at(10, 50), lands=at(12, 24))
    fake_flights.route("UA2199", dep="LAX", arr="SFO", leaves="10:50", lands="12:24", minutes=94)
    fake_flights.route("UA2199", dep="SFO", arr="DEN", leaves="14:25", lands="18:01", minutes=156)
    return fake_flights


async def gmails_event(scenario: Scenario, ready: FakeGcal) -> None:
    ready.add_event(
        ERIN,
        at(14, 35, month=11, day=3).isoformat(),
        at(17, 14, month=11, day=3).isoformat(),
        summary="Flight to Denver (UA 2199)",
        location="San Francisco SFO",
    )
    await scenario.run_periodic("calendar.busy")


async def told(scenario: Scenario) -> str:
    scenario.primary.queue_tool_call(
        "follow_flight", follow(flight="UA 2199", day="the 3rd of November", use="dropoff")
    )
    scenario.primary.queue_text("On it.")
    await scenario.say("Erin", SAID)
    return next(s for s in scenario.inbox("Erin") if s.startswith("Got it"))


async def test_bug_367_the_calendars_time_is_said_and_kept(
    scenario: Scenario, ready: FakeGcal, two_legs: FakeFlights
) -> None:
    await gmails_event(scenario, ready)
    said = await told(scenario)
    assert said.startswith(
        "Got it: dropping Mom off for UA 2199, San Francisco to Denver, Tuesday 3 Nov. "
        "It leaves at 2:35 pm, from the calendar."
    ), said
    assert said.endswith("I'll start checking it the day before.")
    [flight] = flights(scenario).watching()
    assert (flight.dep, flight.arr) == ("SFO", "DEN")

    # F112b: nothing is asked of AirLabs until the day before, and nothing said
    calls, before = two_legs.calls, len(scenario.inbox("Erin"))
    for day in range(22, 32):
        await to(scenario, at(12, day=day), "flights.watch")
    await to(scenario, at(12, month=11, day=1), "flights.watch")
    assert two_legs.calls == calls
    assert flights(scenario).watching()[0].reading == flight.reading

    # the day before: the Los Angeles leg is the nearest still, and changes nothing
    two_legs.set(
        "UA2199", dep="LAX", arr="SFO",
        leaves=at(10, 50, month=11, day=2), lands=at(12, 24, month=11, day=2),
    )  # fmt: skip
    await to(scenario, at(12, month=11, day=2), "flights.watch")
    assert two_legs.calls > calls
    kept = flights(scenario).watching()[0].reading
    assert kept is not None and kept.scheduled_dep == at(14, 35, month=11, day=3)

    # the day: Los Angeles still in the air, and hers is running late
    two_legs.set(
        "UA2199", dep="LAX", arr="SFO",
        leaves=at(10, 50, month=11, day=3), lands=at(12, 24, month=11, day=3),
    )  # fmt: skip
    two_legs.also(
        "UA2199", dep="SFO", arr="DEN",
        leaves=at(14, 35, month=11, day=3), lands=at(17, 14, month=11, day=3),
    )  # fmt: skip
    await to(scenario, at(11, month=11, day=3), "flights.watch")
    now = flights(scenario).watching()[0].reading
    assert now is not None and (now.dep_iata, now.provisional) == ("SFO", False)
    assert not any("LAX" in s or "Los Angeles" in s for s in scenario.inbox("Erin")[before:])


async def test_the_flights_own_event_isnt_a_second_drive(
    scenario: Scenario, ready: FakeGcal, two_legs: FakeFlights, fake_travel: FakeTravel
) -> None:
    """At the airport already, dropping her off: not "leave for Flight to Denver" too."""
    fake_travel.place("San Francisco SFO", 37.6155, -122.3900)
    await gmails_event(scenario, ready)
    await told(scenario)
    for quarter in range(8):
        when = at(12, month=11, day=3) + timedelta(minutes=15 * quarter)
        await to(scenario, when, "calendar.busy", "travel.heads_up")
    drives = [s for s in scenario.inbox("Erin") if "leave" in s and "about 35 min" in s]
    assert len(drives) == 1 and drives[0].startswith('"Dropping Mom off at SFO"'), drives


async def test_without_the_event_its_the_usual_time_of_the_leg_from_home(
    scenario: Scenario, ready: FakeGcal, two_legs: FakeFlights
) -> None:
    said = await told(scenario)
    assert "UA 2199, San Francisco to DEN, Tuesday 3 Nov. It usually leaves at 2:25 pm." in said


async def test_which_leg_is_asked_when_nothing_says(
    scenario: Scenario, fake_flights: FakeFlights, fake_travel: FakeTravel
) -> None:
    """No home saved: either airport could be theirs, so neither is taken."""
    fake_flights.set("UA2199", dep="LAX", arr="SFO", leaves=at(10, 50), lands=at(12, 24))
    fake_flights.route("UA2199", dep="LAX", arr="SFO", leaves="10:50", lands="12:24", minutes=94)
    fake_flights.route("UA2199", dep="SFO", arr="DEN", leaves="14:25", lands="18:01", minutes=156)
    scenario.primary.queue_tool_call(
        "follow_flight", follow(flight="UA 2199", day="tomorrow", use="dropoff")
    )
    scenario.primary.queue_text("On it.")
    await scenario.say("Erin", "Mom's on UA 2199 tomorrow, I'm taking her")
    question = (
        "UA 2199 is more than one flight a day: Los Angeles to San Francisco at 10:50 am and San "
        "Francisco to DEN at 2:25 pm. Which one is Mom on, tomorrow?"
    )
    assert question in scenario.inbox("Erin")
    await to(scenario, at(20), "flights.watch")
    [flight] = flights(scenario).watching()
    assert flight.reading is None and scenario.inbox("Erin").count(question) == 1
    await scenario.tap("Erin", "San Francisco to DEN")
    [flight] = flights(scenario).watching()
    assert flight.dep == "SFO" and flight.reading is not None
    assert "It usually leaves at 2:25 pm." in scenario.inbox("Erin")[-1]


async def test_a_flight_followed_without_times_gets_them(
    scenario: Scenario, ready: FakeGcal, two_legs: FakeFlights
) -> None:
    """As Mom's was on 24 December: no times, no leg. They come from the calendar, and are said."""
    await gmails_event(scenario, ready)
    book, erin = flights(scenario), scenario.member("Erin")
    book.follow(erin, "UA2199", at(12, month=11, day=3).date(), "dropoff", [book.guest("Mom")],
                driver=erin)  # fmt: skip
    asked = len(two_legs.asked)
    await to(scenario, at(12), "flights.watch")
    said = scenario.inbox("Erin")[-1]
    assert said.startswith(
        "I have times for UA 2199, San Francisco to Denver, Tuesday 3 Nov. "
        "It leaves at 2:35 pm, from the calendar."
    ), said
    assert len(two_legs.asked) == asked  # only its legs were read, once
    await to(scenario, at(20), "flights.watch")
    assert two_legs.routes_asked == ["UA2199"]


# ----- F112c: "let me check on it" ----------------------------------------------------------

PROMISE = "The airline schedule for that date should be published by now\u2014let me check on it."


async def test_let_me_check_checks(
    scenario: Scenario, ready: FakeGcal, two_legs: FakeFlights
) -> None:
    await gmails_event(scenario, ready)
    await told(scenario)
    asked = len(two_legs.asked)
    scenario.primary.queue_text(PROMISE)
    scenario.primary.queue_tool_call("check_flight", {"flight": ""})
    scenario.primary.queue_text("It leaves at 2:35 pm, from the calendar.")
    replies = await scenario.say("Erin", "Has the schedule not been published?")
    assert replies[-1] == "It leaves at 2:35 pm, from the calendar."
    assert not any("let me check" in r for r in replies)
    assert len(two_legs.asked) == asked + 1  # asked now, far off as it is
    result = str(scenario.primary.last_request.messages[-1])
    assert "Mom's flight, UA 2199" in result and "Monday 2 Nov" in result


async def test_a_look_only_promised_twice_isnt_sent(scenario: Scenario) -> None:
    scenario.primary.queue_text(PROMISE)
    scenario.primary.queue_text("Let me check on that now.")
    replies = await scenario.say("Erin", "Has the schedule not been published?")
    assert replies[-1] == NOT_CHECKED_TEXT


async def test_check_flight_with_none_followed(
    scenario: Scenario, fake_flights: FakeFlights, fake_travel: FakeTravel
) -> None:
    scenario.primary.queue_tool_call("check_flight", {"flight": "UA 9"})
    scenario.primary.queue_text("I'm not following that one.")
    await scenario.say("Erin", "Is UA 9 on time?")
    assert "isn't following UA 9" in str(scenario.primary.last_request.messages[-1])


async def test_a_failed_first_look_is_tried_once_more(
    scenario: Scenario, ready: FakeGcal, two_legs: FakeFlights
) -> None:
    two_legs.fail(times=20)
    said = await told(scenario)
    assert "I couldn't check its times yet: the flight service didn't answer." in said
    calls = two_legs.calls
    await to(scenario, at(12) + timedelta(minutes=0), "flights.watch")
    tried = two_legs.calls
    assert tried > calls
    await to(scenario, at(13), "flights.watch")
    assert two_legs.calls == tried
