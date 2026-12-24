"""FL6: our own flight and a drop-off. Erin flies HA 11, San Francisco to Honolulu, at 7:25
am on Thursday 22 October 2026, with a checked bag and PreCheck: check-in on Wednesday, the
plan at 8 pm, a posted delay that bag drop holds to 5 minutes, a gate change."""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from tests.fakes.flights import FakeFlights
from tests.fakes.gcal_api import FakeGcal
from tests.fakes.travel import FakeTravel
from tests.scenarios.harness import Scenario
from tests.scenarios.test_flight_pickup import to, why
from tests.scenarios.test_flights import flights, follow
from tests.scenarios.test_travel import PACIFIC
from tests.scenarios.test_travel import ready as ready
from themi_home.flight_times import AIRPORTS

__all__ = ["ready"]
LEAVES = datetime(2026, 10, 22, 7, 25, tzinfo=PACIFIC)


def at(hour: int, minute: int = 0, day: int = 21) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=PACIFIC)


def clock_of(text: str, before: str) -> datetime:
    """The time said just after `before` ("leaving at 5:35 am"), on Thursday."""
    found = re.search(re.escape(before) + r" (\d{1,2})(?::(\d\d))? (am|pm)", text)
    assert found, text
    hour = int(found.group(1)) % 12 + (12 if found.group(3) == "pm" else 0)
    return at(hour, int(found.group(2) or 0), day=22)


async def test_our_flight_from_check_in_to_a_delay(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel, fake_flights: FakeFlights
) -> None:
    fake_travel.place(AIRPORTS["SFO"].departures_curb, 37.6155, -122.3900)
    fake_flights.set("HA11", dep="SFO", arr="HNL", leaves=LEAVES,
                     lands=LEAVES + timedelta(hours=5, minutes=35), dep_gate="A1")  # fmt: skip
    book = flights(scenario)
    book.change_traveller(book.for_member(scenario.member("Erin")), precheck=True)
    scenario.primary.queue_tool_call(
        "follow_flight", follow(flight="HA 11", day="tomorrow", who=["me"], use="ours")
    )
    scenario.primary.queue_text("On it.")
    await scenario.say("Erin", "I'm on HA 11 tomorrow morning")
    [said] = [s for s in scenario.inbox("Erin") if s.startswith("Got it")]
    assert said.startswith("Got it: you're on HA 11, San Francisco to Honolulu, tomorrow.")
    assert "It leaves at 7:25 am." in said
    # HA closes bag drop 45 minutes before, after security starts, so security binds
    assert "gets you to bag drop by 6:35 am and the gate as boarding starts at 6:55 am" in said
    leave = clock_of(said, "Leaving at")
    [flight] = book.watching()
    assert flight.use == "ours" and flight.bag

    # Check-in is open (24 hours before): said once
    await to(scenario, at(9, 5), "flights.depart")
    await to(scenario, at(9, 7), "flights.depart")
    check_in = [s for s in scenario.inbox("Erin") if s.startswith("Check-in for HA 11")]
    assert check_in == [
        "Check-in for HA 11 is open. Doing it now means no counter tomorrow, only bag drop."
    ]
    await scenario.tap("Erin", "Remind me tonight")
    assert scenario.inbox("Erin")[-1] == "Okay, I'll remind you at 7 pm."
    await to(scenario, at(19, 1), "flights.depart")
    assert scenario.inbox("Erin")[-1] == "A reminder: check in for HA 11 before tomorrow."
    await scenario.tap("Erin", "Checked in")

    # The plan, at 8 pm, with when to be up (her usual 15 minutes to get ready)
    await to(scenario, at(20, 1), "flights.depart")
    [plan] = [s for s in scenario.inbox("Erin") if s.startswith("For tomorrow:")]
    assert plan.startswith("For tomorrow: HA 11 leaves SFO at 7:25 am. Leaving at ")
    up = clock_of(plan, "that's up by")
    assert clock_of(plan, "Leaving at") == leave and leave - up == timedelta(minutes=15)

    # A posted delay of 40 minutes: half would be 20, but bag drop (45 before the scheduled
    # time, plus 10 to drop it) holds it to 5, too small to call a move; said at once with
    # a gate change
    fake_flights.estimate("HA11", leaves=LEAVES + timedelta(minutes=40))
    fake_flights.gate("HA11", dep_gate="A3")
    sent = await to(scenario, at(4, 0, day=22), "flights.watch")
    changed = [s for s in scenario.inbox("Erin") if s.startswith("HA 11 has moved")]
    assert changed == [
        "HA 11 has moved to gate A3, and now leaves at 8:05 am. Bag drop still closes on the "
        f"scheduled time, so leaving at {said_clock(leave + timedelta(minutes=5))} still works."
    ], scenario.inbox("Erin")
    assert not any("running" in s or "now leaves" in s for s in sent if s not in changed)


def said_clock(moment: datetime) -> str:
    minutes = f":{moment.minute:02d}" if moment.minute else ""
    return f"{moment.hour % 12 or 12}{minutes} {'am' if moment.hour < 12 else 'pm'}"


async def test_a_drop_off_ends_at_the_departures_curb(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel, fake_flights: FakeFlights
) -> None:
    fake_travel.place(AIRPORTS["SFO"].departures_curb, 37.6155, -122.3900)
    fake_flights.set("UA1532", dep="SFO", arr="ORD", leaves=at(17, 0),
                     lands=at(23, 10))  # fmt: skip
    scenario.primary.queue_tool_call(
        "follow_flight", follow(day="today", use="dropoff", driver="Erin")
    )
    scenario.primary.queue_text("On it.")
    await scenario.say("Erin", "I'm taking Mom to SFO for UA 1532 today")
    [said] = [s for s in scenario.inbox("Erin") if s.startswith("Got it")]
    assert said.startswith("Got it: dropping Mom off for UA 1532")
    # carry-on rules don't apply: a checked bag, so the curb is 75 minutes before
    assert "gets her there by 3:45 pm, in time for bag drop." in said
    leave = clock_of(said, "Leaving at").replace(day=21)
    assert "driving to the airport" in why(scenario, leave + timedelta(minutes=5))
    await scenario.tap("Erin", "Carry-on only")
    assert "gets her there by 3:55 pm." in scenario.inbox("Erin")[-1]


async def test_two_flying_and_an_afternoon_plan(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel, fake_flights: FakeFlights
) -> None:
    fake_travel.place(AIRPORTS["SFO"].departures_curb, 37.6155, -122.3900)
    leaves = at(17, 0, day=22)
    fake_flights.set("HA11", dep="SFO", arr="HNL", leaves=leaves,
                     lands=leaves + timedelta(hours=5, minutes=35))  # fmt: skip
    scenario.primary.queue_tool_call(
        "follow_flight",
        follow(flight="HA 11", day="tomorrow", who=["me", "Husband"], use="ours"),
    )
    scenario.primary.queue_text("On it.")
    await scenario.say("Erin", "We're on HA 11 tomorrow afternoon")
    [said] = [s for s in scenario.inbox("Erin") if s.startswith("Got it")]
    assert said.startswith("Got it: you and Husband are on HA 11")
    [theirs] = [s for s in scenario.inbox("Husband") if s.startswith("Got it")]
    assert theirs.startswith("Got it: Erin and you are on HA 11")
    await to(scenario, at(20, 1), "flights.depart")
    [plan] = [s for s in scenario.inbox("Erin") if s.startswith("For tomorrow:")]
    assert plan.endswith("Getting ready starts around 3:05 pm.") and "up by" not in plan
