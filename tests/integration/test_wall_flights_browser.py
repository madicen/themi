"""F112d (Michael, 24 Dec 2026): the flights on the wall look like the rest of it: rows and cards
on a tinted ground as the to-dos are, with a plane on a tile. Skipped without Chrome.

    LOOK_OUT=/tmp/look .venv/bin/python -m pytest tests/integration/test_wall_flights_browser.py

saves what it saw there, light and dark."""

from __future__ import annotations

import json
import os
from datetime import timedelta
from pathlib import Path

import pytest

from tests.fakes.flights import FakeFlights
from tests.integration.test_session_page_browser import CHROME, page_in_chrome
from tests.integration.test_wall_screen import screen, task
from tests.integration.test_wall_top_browser import the_wall
from tests.pictures.readme import shot
from tests.scenarios.harness import Scenario
from tests.scenarios.test_flight_pickup import LANDS
from tests.scenarios.test_flight_wall import walled
from tests.scenarios.test_flights import follow
from themi import clock

__all__ = ["walled"]  # the fixture
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")

LOOKS = """(function () {
  function look(s) {
    var e = document.querySelector('#wall-columns ' + s);
    if (!e) return null;
    var c = getComputedStyle(e);
    return {back: c.backgroundColor, radius: c.borderRadius, size: c.fontSize,
            caps: c.textTransform, left: c.borderLeftWidth};
  }
  var wide = [];
  document.querySelectorAll('#wall-columns [class^="wall-flight"], #wall-columns [class*=" wall-flight"]')
    .forEach(function (e) {
      if (e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).display !== 'inline')
        wide.push(e.className + ': ' + e.textContent.trim());
    });
  return JSON.stringify({
    row: look('.wall-flight-dropoff.wall-flight-row'), todo: look('.wall-entry .wall-item'),
    title: look('.wall-flight-title'), todoTitle: look('.wall-entry .wall-title'),
    card: look('section.wall-flight'), cardTitle: look('section.wall-flight h3'),
    heading: look('.wall-flight-coming h3'), todoHeading: look('.wall-col-body > h3'),
    wide: wide
  });
})()"""  # noqa: E501


async def test_the_flights_look_like_the_rest(walled: Scenario, fake_flights: FakeFlights) -> None:
    home = LANDS + timedelta(days=3)
    fake_flights.set("UA1532", dep="ORD", arr="SFO", leaves=LANDS - timedelta(hours=4, minutes=12),
                     lands=LANDS)  # fmt: skip
    fake_flights.set("HA11", dep="SFO", arr="HNL", leaves=home, lands=home + timedelta(hours=5))
    late = LANDS + timedelta(days=12)
    fake_flights.set("UA2199", dep="SFO", arr="DEN", leaves=late, lands=late + timedelta(hours=2))
    for args in (
        follow(day="today"),
        follow(flight="HA 11", day="Saturday", who=["me"], use="ours"),
        follow(flight="UA 2199", day="the 2nd of November", use="dropoff"),
    ):
        walled.primary.queue_tool_call("follow_flight", args)
        walled.primary.queue_text("On it.")
        await walled.say("Erin", "Follow it")
    await task(walled, "Erin", "Move Mimi's box upstairs", both="shared")
    page = await screen(walled)
    clock.resume()
    async with page_in_chrome(walled, walled.member("Erin"), "body", width=1080,
                              height=1920) as tab:  # fmt: skip
        await the_wall(tab, page, "Wednesday, October 21")
        seen = json.loads(await tab.value(LOOKS))
        assert seen["wide"] == []
        assert seen["row"]["back"] == seen["todo"]["back"]
        assert seen["row"]["radius"] == seen["todo"]["radius"]
        assert seen["title"]["size"] == seen["todoTitle"]["size"]
        assert (seen["card"]["left"], seen["cardTitle"]["caps"]) == ("0px", "none")
        assert seen["heading"] == {**seen["todoHeading"]}
        if out := os.environ.get("LOOK_OUT"):
            Path(out).mkdir(parents=True, exist_ok=True)
            for dark in (False, True):
                await tab.value(
                    f"document.documentElement.classList.toggle('dark', {str(dark).lower()}); true"
                )
                png = await shot(tab, 1080, 1920, dark=dark)
                (Path(out) / f"flights{'-dark' if dark else ''}.png").write_bytes(png)
