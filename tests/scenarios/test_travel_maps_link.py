"""F67c (Michael's idea #301): when it's time to leave, the address on its own, with a
button that opens Google Maps with the route. Wednesday 21 October 2026, 9 am; home is
12 Main St, the dentist at 3 pm at 32449 Marina Ct, 35 minutes away."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.travel import FakeTravel
from tests.scenarios.harness import Scenario
from tests.scenarios.test_route_stops import SHELL, gas, keep_shell
from tests.scenarios.test_travel import at, local
from tests.scenarios.test_travel import ready as ready
from tests.scenarios.test_triage import ERIN
from themi_google.travel import TravelPreferences, maps_link

__all__ = ["gas", "ready"]

MARINA = "32449 Marina Ct #2, Union City, CA 94587"


@pytest.fixture
def marina(scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel) -> FakeGcal:
    fake_travel.place(MARINA, 37.590, -122.040)
    ready.add_event(ERIN, local(15), local(16), summary="Recital", location=MARINA)
    return ready


def query(url: str) -> dict[str, list[str]]:
    parts = urlsplit(url)
    assert (parts.scheme, parts.netloc, parts.path) == ("https", "www.google.com", "/maps/dir/")
    return parse_qs(parts.query)


def link_buttons(scenario: Scenario) -> list[dict]:
    return [
        b
        for p in scenario.telegram.calls("sendMessage")
        for row in (p.get("reply_markup") or {}).get("inline_keyboard", [])
        for b in row
        if b.get("url")
    ]


def test_the_link_is_encoded_with_its_stop() -> None:
    url = maps_link(MARINA, stop="Shell, 400 Oak St, Springfield")
    assert query(url) == {
        "api": ["1"],
        "destination": [MARINA],
        "travelmode": ["driving"],
        "waypoints": ["Shell, 400 Oak St, Springfield"],
    }
    assert "%23" in url and "#" not in url  # "#2" isn't cut off as a fragment
    assert "origin" in query(maps_link(MARINA, origin=(37.75, -122.45)))


async def test_bug_301_the_address_follows_the_heads_up_with_a_maps_button(
    scenario: Scenario, marina: FakeGcal
) -> None:
    assert await at(scenario, 14, 10) == [
        '"Recital" at 3 pm, about 35 min with traffic: leave around 2:25 pm.'
    ]
    inbox = scenario.inbox("Erin")
    assert inbox[-2].startswith('"Recital" at 3 pm') and inbox[-1] == MARINA
    (button,) = link_buttons(scenario)
    assert button["text"] == "Open in Maps"
    assert query(button["url"])["destination"] == [MARINA]
    await at(scenario, 14, 15)
    assert scenario.inbox("Erin").count(MARINA) == 1  # once


async def test_the_stop_is_on_the_way_in_maps(scenario: Scenario, gas: FakeGcal) -> None:
    await keep_shell(scenario)
    await at(scenario, 13, 55)
    await at(scenario, 13, 58)  # F72a: both held until getting ready starts (leave 2:13)
    (button,) = link_buttons(scenario)
    assert query(button["url"])["waypoints"] == [f"{SHELL.name}, {SHELL.address}"]
    assert scenario.inbox("Erin")[-1] == "Smile Dental"


async def test_switched_off_it_sends_no_address(scenario: Scenario, marina: FakeGcal) -> None:
    erin = scenario.member("Erin")
    scenario.app.services.store.save_preferences(erin, erin.id, TravelPreferences, maps_link=False)
    await at(scenario, 14, 10)
    assert MARINA not in scenario.inbox("Erin") and link_buttons(scenario) == []
