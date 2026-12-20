"""F95, F96, F105 (Michael): the night screen in a real headless Chrome, with the baby's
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
from themi.accounts import SYSTEM, Role
from themi.core import keys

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


LAID_OUT = """(function () {
  var people = [...document.querySelectorAll('.night-person')].map(function (p) {
    return p.getBoundingClientRect();
  });
  var rows = [...new Set(people.map(function (r) { return Math.round(r.top); }))];
  var foot = document.querySelector('.night-hint').getBoundingClientRect().top;
  var lists = [...document.querySelectorAll('.night-scroll')].filter(function (l) {
    return l.scrollHeight > l.clientHeight + 4;
  });
  return JSON.stringify({
    rows: rows.map(function (y) {
      return people.filter(function (r) { return Math.round(r.top) === y; }).length;
    }),
    over: document.querySelector('.night-people').getBoundingClientRect().bottom > foot,
    scrolls: lists.length,
    faded: lists.filter(function (l) { return l.classList.contains('more-below'); }).length
  });
})()"""


@pytest.mark.parametrize(
    "width, height, rows", [(1080, 1920, [3, 3]), (1920, 1080, [6]), (360, 740, [1] * 6)]
)
async def test_f105_six_people_and_a_very_long_routine(
    wall: Scenario, width: int, height: int, rows: list[int]
) -> None:
    """A row of three upright, one row on a wide frame, one list on a phone. Only what's too
    long scrolls: it fades, scrolling it doesn't wake the wall, and a refresh keeps its place."""
    routines = wall.app.services.get(keys.routines)
    for name in ("Ellie", "Sam", "Grace", "Theo"):
        member = wall.app.store.create_member(SYSTEM, name, Role.MEMBER)
        evening = routines.find(member, "Evening")
        assert evening is not None
        routines.add_item(evening, "Put the tablet on its charger")
    for n in range(15):
        step(wall, "Erin", "Evening", f"Fill water bottle {n}")
    step(wall, "Husband", "Evening", "Brush teeth")
    at(wall, 23, 33)
    logged(wall)
    page = await screen(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=width, height=height) as tab:
        await drawn(tab, page)
        await tab.value("document.body.classList.add('night'); true")
        assert await until(
            lambda: tab.value("!!document.querySelector('.night-scroll.more-below')")
        )
        laid = json.loads(await tab.value(LAID_OUT))
        assert laid == {"rows": rows, "over": False, "scrolls": 1, "faded": 1}
        assert await tab.value(MISFITS) == ""
        await tab.value(
            "window.list = document.querySelector('.more-below'); list.scrollTop = 90; 1"
        )
        assert await until(lambda: tab.value("list.classList.contains('more-above')"))
        await tab.value(
            "list.dispatchEvent(new PointerEvent('pointerdown',"
            "{bubbles: true, cancelable: true})); 1"
        )
        assert not await tab.value("document.body.classList.contains('awake')")
        await tab.value(
            "(function () { var night = document.querySelector('#wall-night');"
            "var told = function (name) { night.dispatchEvent(new CustomEvent(name,"
            "{bubbles: true, detail: {target: night}})); };"
            "told('htmx:beforeSwap'); night.innerHTML = night.innerHTML; told('htmx:afterSwap');"
            "return true; })()"
        )
        assert await tab.value("document.querySelector('.night-scroll.more-above').scrollTop") == 90
