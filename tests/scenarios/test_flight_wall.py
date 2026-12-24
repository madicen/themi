"""FL4: a pickup on the wall: the card in Together, its chip and tiles through the day, the
flights coming, and the wall's own countdown at the leave time. Erin meets Mom's flight at
SFO on Wednesday 21 October 2026."""

from __future__ import annotations

import html
from collections.abc import AsyncIterator
from datetime import timedelta

import pytest

from tests.fakes.flights import FakeFlights
from tests.fakes.gcal_api import FakeGcal
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.travel import FakeTravel
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import web_client
from tests.integration.test_wall_alerts import HOME
from tests.integration.test_wall_screen import frame, with_wall, words
from tests.scenarios.harness import Scenario
from tests.scenarios.test_flight_pickup import LANDS, at, to
from tests.scenarios.test_flights import follow
from tests.scenarios.test_triage import ERIN, link
from themi_home import keys
from themi_home.flight_times import AIRPORTS


@pytest.fixture
async def walled(
    family: SeededFamily,
    fake_telegram: FakeTelegram,
    fake_google: FakeGoogle,
    fake_gcal: FakeGcal,
    fake_travel: FakeTravel,
    fake_flights: FakeFlights,
) -> AsyncIterator[Scenario]:
    """The wall, Erin's calendar linked, home saved, SFO on the map, and Flights."""
    s = with_wall(family, fake_telegram, google=fake_google, gcal=fake_gcal, travel=fake_travel,
                  flights=fake_flights)  # fmt: skip
    await s.start()
    try:
        async with web_client(s) as site:
            await link(s, site, fake_google, "Erin", ERIN)
        fake_travel.place(HOME, 37.700, -122.400)
        fake_travel.place(AIRPORTS["SFO"].curb, 37.6155, -122.3900)
        travel = s.app.services.maybe(keys.travel)
        assert travel is not None
        await travel.set_home(HOME)
        fake_travel.minutes = 35
        yield s
    finally:
        await s.stop()


def card(page: str) -> str:
    start = page.index('<section class="wall-flight ')
    return html.unescape(words(page[start : page.index("</section>", start)]))


async def test_the_pickup_card_through_the_day(walled: Scenario, fake_flights: FakeFlights) -> None:
    scenario = walled
    fake_flights.set("UA1532", dep="ORD", arr="SFO", leaves=LANDS - timedelta(hours=4, minutes=12),
                     lands=LANDS)  # fmt: skip
    fake_flights.set("HA11", dep="SFO", arr="HNL", leaves=LANDS + timedelta(days=3),
                     lands=LANDS + timedelta(days=3, hours=5))  # fmt: skip
    for args in (follow(day="today"), follow(flight="HA 11", day="Saturday", who=["me"],
                                             use="ours")):  # fmt: skip
        scenario.primary.queue_tool_call("follow_flight", args)
        scenario.primary.queue_text("On it.")
        await scenario.say("Erin", "Follow it")
    async with web_client(scenario) as wall:
        await frame(scenario, wall)
        page = (await wall.get("/wall")).text
        shown = card(page)
        assert shown.startswith("Picking up Mom · SFO On time UA 1532 · Chicago to San Francisco")
        assert "Erin driving" in shown
        assert "At the gate 4:35 pm" in shown and "She's out 5:20 pm with a bag" in shown
        assert "Leave 4:" in shown and "min drive" in shown
        assert "energy" not in shown.lower()
        assert (
            "Flights we're following Erin flying Saturday · leaves 4:27 pm HA 11 · San Francisco"
        ) in html.unescape(words(page))

        fake_flights.move("UA1532", minutes=55)
        await to(scenario, at(10), "flights.watch")
        shown = card((await wall.get("/wall")).text)
        assert "About 55 min late" in shown and "At the gate 5:30 pm was 4:35 pm" in shown

        fake_flights.depart("UA1532", percent=40)
        await to(scenario, at(13), "flights.watch")
        page = (await wall.get("/wall")).text
        assert "In the air" in card(page) and 'aria-valuenow="40"' in page

        # The wall's own countdown at the leave time, from travel's heads-up
        await to(scenario, at(17, 25), "calendar.busy", "travel.heads_up")
        alerts = html.unescape(words((await wall.get("/wall/part/alerts")).text))
        assert "until we leave at 5:35" in alerts

        fake_flights.cancel("UA1532")
        await to(scenario, at(17, 30), "flights.watch")
        shown = card((await wall.get("/wall")).text)
        assert "Cancelled" in shown and "The airline will rebook her." in shown
        assert "At the gate \u2014" in shown


async def test_a_guests_card_says_only_the_name_flight_and_times(
    walled: Scenario, fake_flights: FakeFlights
) -> None:
    scenario = walled
    fake_flights.set("UA1532", dep="ORD", arr="SFO", leaves=LANDS - timedelta(hours=4, minutes=12),
                     lands=LANDS)  # fmt: skip
    sams = follow(day="today", bag="no", who=["Sam"], pronouns="he")
    scenario.primary.queue_tool_call("follow_flight", sams)
    scenario.primary.queue_text("On it.")
    await scenario.say("Erin", "Sam's on UA 1532 today")
    async with web_client(scenario) as wall:
        await frame(scenario, wall)
        shown = card((await wall.get("/wall")).text)
    assert shown.startswith("Picking up Sam")
    assert "He's out" in shown and "carry-on" in shown
    for private in ("he/him", "Global Entry", "assistance", "pronoun"):
        assert private not in shown
