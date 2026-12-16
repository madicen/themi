"""F95, F96 (Michael, 2026-12-16): the night screen in a real headless Chrome, with the baby's
card and the last call, upright, on a wide frame and on a phone: nothing cut off or over
anything else, and its buttons work without waking the wall. Skipped without Chrome."""

from __future__ import annotations

import json

import pytest

from tests.integration.test_session_page_browser import CHROME, page_in_chrome, until
from tests.integration.test_wall_baby_card_browser import FONTS
from tests.integration.test_wall_night import at
from tests.integration.test_wall_phone_baby_browser import drawn, logged
from tests.integration.test_wall_screen import screen, step, wall
from tests.scenarios.harness import Scenario
from tests.scenarios.test_baby import shifts
from tests.scenarios.test_baby_wall import post_tap
from themi import clock

__all__ = ["wall"]  # the fixture
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")

SIZES = [(1080, 1920), (1920, 1080), (360, 740)]

# Each button and the slider at least 44px tall, nothing cut off, one thing under another.
MISFITS = """(function () {
  var night = document.querySelector('.wall-night'), bad = [], foot = 0;
  [...night.children].forEach(function (e) {
    var r = e.getBoundingClientRect();
    if (r.top < foot - 0.5) bad.push(e.className + ' overlaps what is above');
    foot = r.bottom;
  });
  var pad = parseFloat(getComputedStyle(night).paddingBottom);
  var ends = night.getBoundingClientRect().bottom - pad;
  if (Math.abs(foot - ends) > 1) bad.push('the hint is at ' + foot + ', not at the foot ' + ends);
  night.querySelectorAll('button, input').forEach(function (b) {
    var r = b.getBoundingClientRect();
    if (r.height < 43.9 || r.width < 43.9 || r.right > innerWidth)
      bad.push(b.textContent.trim() + ' ' + r.width + 'x' + r.height);
  });
  night.querySelectorAll('*').forEach(function (e) {
    if (e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).display !== 'inline')
      bad.push(e.textContent.trim() + ' needs ' + e.scrollWidth + ', has ' + e.clientWidth);
  });
  return bad.join('; ');
})()"""


def a_night(s: Scenario) -> int:
    for title in ("Start the dishwasher", "Fill the water bottles"):
        step(s, "Erin", "Evening", title)
    step(s, "Husband", "Evening", "Brush teeth")
    at(s, 23, 33)
    child, husband = logged(s), s.member("Husband")
    shifts(s).set(husband, husband, clock.now().date())
    return child


@pytest.mark.parametrize("font", FONTS)
@pytest.mark.parametrize("ask", ["", "feed", "diaper"])
@pytest.mark.parametrize("width, height", SIZES)
async def test_the_night_screen_fits(
    wall: Scenario, width: int, height: int, ask: str, font: str
) -> None:
    child = a_night(wall)
    page = await screen(wall)
    night = await post_tap(wall, child=str(child), ask=ask, part="night") if ask else ""
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=width, height=height) as tab:
        await drawn(tab, page)
        if ask:
            await tab.value(f"window.night = {json.dumps(night)}; true")
            await tab.value("document.querySelector('#wall-night').innerHTML = night; true")
        await tab.value("document.body.classList.add('night'); true")
        await tab.value(f"document.body.style.fontFamily = {json.dumps(font)}; true")
        assert await until(
            lambda: tab.value("!!document.querySelector('.night-last').offsetHeight")
        )
        assert await tab.value(MISFITS) == ""


async def test_its_buttons_dont_wake_the_wall_and_the_rest_of_it_does(wall: Scenario) -> None:
    a_night(wall)
    page = await screen(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await drawn(tab, page)

        async def pressed(selector: str) -> bool:
            await tab.value(
                "document.body.classList.add('night'); document.body.classList.remove('awake');"
                f"document.querySelector({json.dumps(selector)}).dispatchEvent("
                "new PointerEvent('pointerdown', {bubbles: true, cancelable: true})); true"
            )
            return bool(await tab.value("document.body.classList.contains('awake')"))

        assert not await pressed(".night-last button")
        assert not await pressed(".baby-night-round")
        assert await pressed(".night-time")
