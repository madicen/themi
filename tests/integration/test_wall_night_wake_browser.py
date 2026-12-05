"""F80b (Michael's bug #325, 5 Dec: "the night mode of the wall frame can be dismissed with a
tap, but that tap can interact with elements on the normal page (e.g. tapping to see the
screen can check off tasks)"): the touch that wakes the wall at night is only a wake; the
next touch acts as normal. The real page and wall.js in headless Chrome at the frame's
1080 x 1920. Skipped without Chrome."""

from __future__ import annotations

import json
import re

import pytest

from tests.integration.test_session_page_browser import CHROME, Tab, page_in_chrome, until
from tests.integration.test_wall_alerts_tuck_browser import CHORE, tap
from tests.integration.test_wall_night import at
from tests.integration.test_wall_person_drag_browser import centre, finger
from tests.integration.test_wall_screen import screen, task, wall
from tests.integration.test_wall_top_browser import the_wall
from tests.scenarios.harness import Scenario
from themi import clock

__all__ = ["wall"]  # the fixture
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")

AWAKE = "document.body.classList.contains('awake')"


async def touch(tab: Tab, x: float, y: float) -> None:
    """A finger's tap, as the frame's screen gives it: the click is aimed where the finger
    lifts, after the wall has woken (a mouse's goes to what was under the press)."""
    await finger(tab, "touchStart", x, y)
    await finger(tab, "touchEnd", x, y)


async def night_wall(s: Scenario, tab: Tab) -> None:
    """Erin's to-do on the wall at 11:33 pm, wall.js running, and each click that reaches a
    to-do counted in window.ticks."""
    await task(s, "Erin", "Vet")
    at(s, 23, 33)
    page = await screen(s)
    assert 'data-night="1"' in page
    script = re.search(r'<script src="([^"]*wall\.js[^"]*)"', page)
    assert script is not None
    clock.resume()
    await the_wall(tab, page, "Wednesday, October 21")
    await tab.value(
        "window.ticks = 0; document.addEventListener('click', function (e) {"
        f" if (e.target.closest({json.dumps(CHORE)})) window.ticks++; }});"
        f"var s = document.createElement('script'); s.src = {json.dumps(script.group(1))};"
        "s.onload = function () { window.wallLoaded = true; };"
        "document.head.appendChild(s); true"
    )
    assert await until(lambda: tab.value("window.wallLoaded === true"))
    assert await tab.value("document.body.classList.contains('night')")


async def test_the_waking_touch_ticks_nothing_and_the_next_one_does(wall: Scenario) -> None:
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await night_wall(wall, tab)
        # where the to-do is once the wall shows; then asleep again
        await tap(tab, 540, 960)
        assert await until(lambda: tab.value(AWAKE))
        x, y = await centre(tab, CHORE)
        assert await tab.value("window.ticks") == 0
        await tab.value("document.body.classList.remove('awake'); true")
        # the waking touch, right where the to-do will be
        await touch(tab, x, y)
        assert await until(lambda: tab.value(AWAKE))
        assert await tab.value("window.ticks") == 0, "the waking touch went through to the to-do"
        # awake: the next touch ticks it
        await touch(tab, x, y)
        assert await until(lambda: tab.value("window.ticks === 1"))
