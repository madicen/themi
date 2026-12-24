"""FL1: following a flight from chat: "Mom's on UA 1532 Thursday, can you get her?"."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from tests.fakes.flights import FakeFlights
from tests.fakes.travel import FakeTravel
from tests.scenarios.harness import Scenario
from themi_home import keys
from themi_home.flight_book import Flights


def flights(scenario: Scenario) -> Flights:
    found = scenario.app.services.maybe(keys.flights)
    assert found is not None
    return found


def follow(**args: Any) -> dict[str, Any]:
    return {
        "flight": args.get("flight", "UA 1532"),
        "day": args.get("day", "Thursday"),
        "who": args.get("who", ["Mom"]),
        "use": args.get("use", "pickup"),
        "pronouns": args.get("pronouns", ""),
        "driver": args.get("driver", ""),
        "bag": args.get("bag", ""),
    }


def moms_flight(fake: FakeFlights) -> None:
    """UA 1532, Chicago to San Francisco on Thursday 22 October: 11:20 am there, 3:32 pm here."""
    fake.set(
        "UA1532",
        dep="ORD",
        arr="SFO",
        leaves=datetime(2026, 10, 22, 16, 20, tzinfo=UTC),
        lands=datetime(2026, 10, 22, 22, 32, tzinfo=UTC),
    )


async def followed(scenario: Scenario, said: str, who: str = "Husband", **args: Any) -> None:
    scenario.primary.queue_tool_call("follow_flight", follow(**args))
    scenario.primary.queue_text("On it.")
    await scenario.say(who, said)


async def test_moms_flight_is_followed_and_its_gate_time_said(
    scenario: Scenario, fake_flights: FakeFlights, fake_travel: FakeTravel
) -> None:
    moms_flight(fake_flights)
    await followed(scenario, "Mom's on UA 1532 Thursday, can you get her?")
    said = scenario.inbox("Husband")
    assert any(
        "Got it: Mom's on UA 1532, Chicago to San Francisco, tomorrow." in s
        and "due at the gate at 3:40 pm" in s
        for s in said
    ), said
    [flight] = flights(scenario).watching()
    assert flight.use == "pickup" and flight.day.isoformat() == "2026-10-22"
    assert flight.lead is not None and flight.lead.name == "Mom" and flight.lead.pronouns == "she"
    assert fake_flights.asked == ["UA1532"]  # only the number left the house

    await scenario.tap("Husband", "Carry-on only")
    assert flights(scenario).watching()[0].bag is False

    await scenario.tap("Husband", "Someone else is getting her")
    await scenario.tap("Husband", "Erin")
    flight = flights(scenario).watching()[0]
    assert flight.driver_id == scenario.member("Erin").id
    assert any("UA 1532" in s for s in scenario.inbox("Erin"))


async def test_a_codeshare_is_followed_by_its_operating_flight(
    scenario: Scenario, fake_flights: FakeFlights, fake_travel: FakeTravel
) -> None:
    fake_flights.set(
        "UA1094",
        dep="ORD",
        arr="SFO",
        leaves=datetime(2026, 10, 22, 16, 20, tzinfo=UTC),
        lands=datetime(2026, 10, 22, 22, 32, tzinfo=UTC),
    )
    fake_flights.answer("VA8178", "airlabs_codeshare_bad_times")
    await followed(scenario, "Mom's on VA 8178 Thursday", flight="VA 8178")
    [flight] = flights(scenario).watching()
    assert (flight.number, flight.operating) == ("VA8178", "UA1094")
    assert any("VA 8178 (flown as UA 1094)" in s for s in scenario.inbox("Husband"))
    await scenario.tap("Husband", "Not a pickup")
    assert scenario.inbox("Husband")[-1] == "What is it instead?"


async def test_an_unknown_number_is_not_followed(
    scenario: Scenario, fake_flights: FakeFlights, fake_travel: FakeTravel
) -> None:
    await followed(scenario, "Mom's on UA 9999 Thursday", flight="UA 9999")
    assert flights(scenario).watching() == []


# ----- FL2: the watcher ---------------------------------------------------------------------


async def watch(scenario: Scenario, *, hours: float = 0, minutes: float = 0) -> list[str]:
    sent = await scenario.advance(hours=hours, minutes=minutes)
    await scenario.run_periodic("flights.watch")
    return sent + await scenario.advance()


async def test_a_morning_of_slips_is_one_message(
    scenario: Scenario, fake_flights: FakeFlights, fake_travel: FakeTravel
) -> None:
    moms_flight(fake_flights)
    await followed(scenario, "Mom's on UA 1532 Thursday, can you get her?")
    before = len(scenario.inbox("Husband"))
    fake_flights.move("UA1532", minutes=10)
    await watch(scenario, hours=22)  # Thursday, 7 am: ten minutes later folds in
    fake_flights.move("UA1532", minutes=55)
    await watch(scenario, minutes=30)
    fake_flights.move("UA1532", minutes=58)
    await watch(scenario, minutes=30)
    said = scenario.inbox("Husband")[before:]
    assert said == [  # FL3 adds when she's out (no drive yet: no home saved here)
        "Mom's flight is running later. It's now due at the gate at 4:35 pm. She'd be out "
        "around 5:20 pm."
    ], said


async def test_a_cancellation_is_said_at_once(
    scenario: Scenario, fake_flights: FakeFlights, fake_travel: FakeTravel
) -> None:
    moms_flight(fake_flights)
    await followed(scenario, "Mom's on UA 1532 Thursday, can you get her?")
    fake_flights.cancel("UA1532")
    await watch(scenario, hours=22)
    assert scenario.inbox("Husband")[-1] == (
        "UA 1532 is cancelled. The airline will rebook her; I'll follow the new flight as "
        "soon as I see it."
    )
    assert flights(scenario).watching() == []
    await scenario.tap("Husband", "Tell me the new flight")
    assert scenario.inbox("Husband")[-1] == (
        "What's the new flight? Something like 'UA 1532 tomorrow' works."
    )
