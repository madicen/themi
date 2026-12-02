"""F70b (bugs #304, #305, #307): the leave card in headless Chrome at the frame's 1080 x 1920.
Themi stands in the card's head, open or tucked, never at the bottom of the screen or behind
the strip; the bar is the time left, against Out the door, so its edge moves towards it.
Skipped without Chrome."""

from __future__ import annotations

import json

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.integration.test_session_page_browser import CHROME, Tab, page_in_chrome
from tests.integration.test_wall_alerts import at, leaving, local, share
from tests.integration.test_wall_screen import screen
from tests.integration.test_wall_top_browser import the_wall
from tests.scenarios.harness import Scenario
from tests.scenarios.test_triage import ERIN

__all__ = ["leaving"]  # the fixture
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")


async def rect(tab: Tab, selector: str) -> dict[str, float]:
    found = await tab.value(
        f"JSON.stringify(document.querySelector({json.dumps(selector)}).getBoundingClientRect())"
    )
    return dict(json.loads(found))


def inside(inner: dict[str, float], outer: dict[str, float]) -> bool:
    return (
        inner["top"] >= outer["top"] - 1
        and inner["bottom"] <= outer["bottom"] + 1
        and inner["left"] >= outer["left"] - 1
        and inner["right"] <= outer["right"] + 1
    )


async def leave_card(s: Scenario, fake_gcal: FakeGcal, tab: Tab) -> None:
    share(s)
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await at(s, 14, 12)
    await the_wall(tab, await screen(s))
    # wall.js's place() isn't run here: give the bar its width from data-w
    await tab.value(
        "document.querySelectorAll('[data-w]').forEach(function (el) {"
        " el.style.width = el.getAttribute('data-w') + '%'; });"
        "document.body.classList.add('alerting'); true"
    )


async def test_themi_stands_in_the_cards_head(leaving: Scenario, fake_gcal: FakeGcal) -> None:
    async with page_in_chrome(
        leaving, leaving.member("Erin"), "body", width=1080, height=1920
    ) as tab:
        await leave_card(leaving, fake_gcal, tab)
        cham = await rect(tab, ".wall-alert .alert-cham .cham")
        assert inside(cham, await rect(tab, ".wall-alert .alert-head")), cham
        assert cham["height"] < 200  # the icon's size, not scene.css's 15rem figure
        # tucked into the strip: still in its pill, nothing poking out behind it
        await tab.value("document.body.classList.add('alerts-tucked'); true")
        cham = await rect(tab, ".wall-alert .alert-cham .cham")
        strip = await rect(tab, ".wall-alert")
        assert inside(cham, strip), (cham, strip)


async def test_the_bar_is_against_out_the_door(leaving: Scenario, fake_gcal: FakeGcal) -> None:
    async with page_in_chrome(
        leaving, leaving.member("Erin"), "body", width=1080, height=1920
    ) as tab:
        await leave_card(leaving, fake_gcal, tab)
        bar = await rect(tab, ".alert-leave .alert-bar")
        fill = await rect(tab, ".alert-leave .alert-fill")
        assert 0 < fill["width"] < bar["width"]
        assert abs(fill["right"] - bar["right"]) <= 1  # it shrinks from the left
        assert fill["left"] > bar["left"] + 1
