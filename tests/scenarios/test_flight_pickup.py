"""FL3: a pickup through the day: when to leave, the heads-up with the cell phone lot, the
drive's load moving with the flight, landing, the gate and Got her. Erin meets Mom's flight
from Chicago at SFO on Wednesday 21 October 2026; out at 5:20 pm with a checked bag."""

from __future__ import annotations

from datetime import datetime, timedelta

from tests.fakes.flights import FakeFlights
from tests.fakes.gcal_api import FakeGcal
from tests.fakes.travel import FakeTravel
from tests.scenarios.harness import Scenario
from tests.scenarios.test_flights import flights, follow
from tests.scenarios.test_travel import PACIFIC
from tests.scenarios.test_travel import ready as ready
from themi import clock
from themi.energy.model import EnergyModel
from themi_home.flight_times import AIRPORTS

__all__ = ["ready"]
LANDS = datetime(2026, 10, 21, 16, 27, tzinfo=PACIFIC)  # gate 4:35, out 5:20


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, 21, hour, minute, tzinfo=PACIFIC)


def why(scenario: Scenario, moment: datetime) -> list[str]:
    energy = scenario.app.services.energy
    assert isinstance(energy, EnergyModel)
    loads = energy.loads_between(scenario.member("Erin"), moment, moment + timedelta(seconds=1))
    return sorted(x.why for x in loads if x.covers(moment))


async def to(scenario: Scenario, moment: datetime, *jobs: str) -> list[str]:
    sent = await scenario.advance(minutes=(moment - clock.now()).total_seconds() / 60)
    for job in jobs:
        await scenario.run_periodic(job)
    return sent + await scenario.advance()


async def test_a_pickup_through_the_day(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel, fake_flights: FakeFlights
) -> None:
    fake_travel.place(AIRPORTS["SFO"].curb, 37.6155, -122.3900)
    fake_flights.set("UA1532", dep="ORD", arr="SFO", leaves=LANDS - timedelta(hours=4, minutes=12),
                     lands=LANDS)  # fmt: skip
    scenario.primary.queue_tool_call("follow_flight", follow(day="today"))
    scenario.primary.queue_text("On it.")
    await scenario.say("Erin", "Mom's on UA 1532 today, can you get her?")
    [said] = [s for s in scenario.inbox("Erin") if s.startswith("Got it")]
    assert "due at the gate at 4:35 pm" in said
    assert "With a checked bag she'd be out around 5:20 pm, so leaving at " in said
    [flight] = flights(scenario).watching()

    # The drive's load is there all afternoon, before any heads-up, and moves with the flight
    assert "driving to the airport" in why(scenario, at(17, 5))
    assert why(scenario, at(16, 5)) == []
    fake_flights.move("UA1532", minutes=-60)
    await to(scenario, at(10), "flights.watch")
    assert "driving to the airport" in why(scenario, at(16, 5))
    assert why(scenario, at(17, 5)) == []
    moved = scenario.inbox("Erin")[-1]
    assert moved.startswith("Mom's flight is running early. It's now due at the gate at 3:35 pm.")
    assert "Nothing to do before then." in moved

    # Travel's heads-up, with the cell phone lot
    await to(scenario, at(15, 25), "calendar.busy", "travel.heads_up")
    heads_up = [s for s in scenario.inbox("Erin") if '"Meeting Mom at SFO" at 4:20 pm' in s]
    assert heads_up, scenario.inbox("Erin")
    assert "the cell phone lot is 4 minutes from arrivals" in heads_up[0]
    assert "plus 5 to settle in" in heads_up[0]  # met at the curb: no parking, 5 early

    # Landed, at the gate, Got her
    fake_flights.land("UA1532", at(15, 25), gate="72", belt="4")
    await to(scenario, at(15, 26), "flights.watch")
    assert scenario.inbox("Erin")[-1] == "She's landed. At gate 72 in about 7 minutes."
    await to(scenario, at(15, 34), "flights.pickup")
    assert scenario.inbox("Erin")[-1] == "At the gate. Her bags come out on belt 4."
    await scenario.tap("Erin", "Got her")
    met = flights(scenario).get(flight.id)
    assert met is not None and met.status == "done"
    assert why(scenario, at(15, 50)) == ["driving home from the airport"]
    assert why(scenario, at(16, 40)) == []
