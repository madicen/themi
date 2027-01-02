"""F113d (Michael, 2026-12-25, after bug #369: "the rest of the phone screens should be checked
for width as well"): nothing on a phone is wider than the phone. A demo family's website and
wall in a real (headless) Chrome, every page and view reached by following the links from
Home, More and the wall's tabs, so a new page is looked at without being listed here. Folds
are opened first. Skipped where Chrome isn't installed."""

from __future__ import annotations

import json
import re

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.travel import FakeTravel
from tests.fixtures import cookbook
from tests.fixtures.chrome import CHROME, Tab, page_in_chrome, until
from tests.fixtures.family import SeededFamily
from tests.fixtures.santa import eve, with_santa
from tests.fixtures.santa import go as santa_at
from tests.pictures.readme import MAIL, at, house, wednesday
from tests.scenarios.harness import Scenario
from tests.scenarios.test_golden import routes_of
from tests.unit.test_cook_screen import lines
from themi import clock
from themi.core import keys as core_keys
from themi_home import keys
from themi_home.body_double import GUIDED

__all__ = ["house"]  # the fixture
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")

# Rows meant to be scrolled sideways by a finger. Another one is added here on purpose.
SIDEWAYS = (
    ".table-wrap", ".code-box", "pre", ".chat-suggest", ".one-row", ".wall-people", ".shell-rail",
    ".cook-going",
    ".session-frame",  # not a row: the drawn room behind the chameleon, cropped by its frame
)  # fmt: skip
# Each phone brings its own font, so what fits must fit in a wide one, as on GitHub's machines.
# (An adopted sheet: the pages' own policy refuses a <style> put in from outside.)
FONT = """(() => {
  const sheet = new CSSStyleSheet();
  sheet.replaceSync("* { font-family: 'DejaVu Sans' !important; }");
  document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
  return getComputedStyle(document.body).fontFamily;
})()"""
# Not pages to look at: they sign out, restart, or leave for another site.
LEAVES = re.compile(
    r"^/(auth|api|login|signed-out|health|session|claim|recovery|modules/restart|recipes/kitchen"
    r"|recipes/export|ai/timing|tasks/heard|wall|chat/log|static|assets)(/|$|\?)"
    r"|\.(csv|pdf|png|jpg|webmanifest|js)|/photo/|/picture|/original/"
)

PHONES = [(390, 844), (320, 568), (844, 390)]

# What sticks out of `root`: past the screen's edge, or wider than its own box, so it's cut off,
# scrolled away or over what's beside it. A box that scrolls down also scrolls sideways when
# what's in it is too wide (bug #369), so it counts. An ellipsis is a cut someone chose.
WIDE = """(root => {
  const W = document.documentElement.clientWidth, sideways = %s, out = [];
  const name = e => e.tagName.toLowerCase() + (typeof e.className === 'string' && e.className
    ? '.' + e.className.trim().split(/\\s+/).join('.') : '');
  const spills = (e, box) => [...e.childNodes].some(n => {  // its own words, past its sides
    if (n.nodeType !== 3 || !n.data.trim()) return false;
    const words = document.createRange(); words.selectNodeContents(n);
    return [...words.getClientRects()].some(w => w.right > box.right + 2 || w.left < box.left - 2);
  });
  if (document.documentElement.scrollWidth > W) out.push('the page: '
    + document.documentElement.scrollWidth + ' wide');
  for (const e of root.querySelectorAll('*')) {
    if (e.closest('svg') !== null && e.tagName !== 'svg') continue;
    if (e.closest('.visually-hidden, .sr-only, [aria-hidden=true], ' + sideways)) continue;
    const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    if (!r.width || !r.height || s.visibility === 'hidden') continue;
    if (r.right > W + 1 || r.left < -1)
      out.push(name(e) + ': ' + Math.round(r.left) + ' to ' + Math.round(r.right));
    else if (s.display !== 'inline' && s.textOverflow !== 'ellipsis'
             && !['INPUT', 'TEXTAREA', 'SELECT'].includes(e.tagName)
             && (s.overflowX !== 'visible' ? e.scrollWidth > e.clientWidth + 1 : spills(e, r)))
      out.push(name(e) + ' holds ' + e.scrollWidth + ' in ' + e.clientWidth);
  }
  return JSON.stringify(out.slice(0, 6));
})(%s)"""


# The view's last button, when the tab bar still covers it with everything scrolled down.
LAST = """(() => {
  document.querySelectorAll('.wall-screen, .wall-sheet').forEach(e => { e.scrollTop = 1e6; });
  const all = [...document.querySelectorAll('#wall-view :is(.sheet-back, .page-home)')];
  const last = all.filter(e => e.getClientRects().length).pop();
  const tabs = document.querySelector('.wall-tabs').getBoundingClientRect();
  return last && last.getBoundingClientRect().bottom > tabs.top + 1 ? 'under the tabs' : '';
})()"""


async def wide(tab: Tab, root: str = "document.body") -> list[str]:
    return list(json.loads(await tab.value(WIDE % (json.dumps(", ".join(SIDEWAYS)), root))))


async def resize(tab: Tab, width: int, height: int) -> None:
    await tab.call("Emulation.setDeviceMetricsOverride", width=width, height=height,
                   deviceScaleFactor=1, mobile=False)  # fmt: skip


async def go(tab: Tab, path: str) -> None:
    await tab.call("Emulation.setScrollbarsHidden", hidden=True)  # a phone's take no room
    await tab.value(f"window.leaving = true; location.href = {json.dumps(path)}; true")
    assert await until(lambda: tab.value(
        "!window.leaving && document.readyState === 'complete' && !!document.body"
    )), f"{path} never loaded"  # fmt: skip
    assert "DejaVu" in await tab.value(FONT)


def shape(path: str) -> str:
    """One of each kind: a second task's page, or another day's, is the same page."""
    return re.sub(r"\d+", "0", path)


async def test_no_page_of_the_website_is_wider_than_a_phone(
    house: Scenario, fake_gcal: FakeGcal
) -> None:
    await wednesday(house, fake_gcal, at(10, 5), child=True)
    clock.resume()
    routes = [r.removeprefix("GET ") for r in routes_of(house) if r.startswith("GET ")]
    waiting = ["/", "/more", *sorted(r for r in routes if "{" not in r)]
    seen: set[str] = set()
    found: dict[str, list[str]] = {}
    async with page_in_chrome(house, house.member("Erin"), "body", width=390, height=844) as tab:
        while waiting:
            path = waiting.pop(0).split("#")[0]
            if shape(path) in seen or LEAVES.search(path):
                continue
            seen.add(shape(path))
            await go(tab, path)
            await tab.value("document.querySelectorAll('details').forEach(d => d.open = true)")
            for width in (390, 320):
                await resize(tab, width, 844)
                if over := await wide(tab):
                    found[f"{path} at {width}"] = over
            waiting += json.loads(await tab.value(
                'JSON.stringify([...document.querySelectorAll("a[href^=\'/\']:not([download])")]'
                ".map(a => a.getAttribute('href')))"
            ))  # fmt: skip
    assert len(seen) >= 30, sorted(seen)
    assert found == {}, json.dumps(found, indent=1)


@pytest.mark.parametrize(("width", "height"), PHONES)
async def test_no_view_of_the_wall_is_wider_than_a_phone(
    house: Scenario, fake_gcal: FakeGcal, width: int, height: int
) -> None:
    await wednesday(house, fake_gcal, at(10, 5), child=True)
    clock.resume()
    found: dict[str, list[str]] = {}
    waiting: list[str]
    seen: set[str]
    links = (
        "JSON.stringify([...document.querySelectorAll('[hx-get]')]"
        ".filter(e => (e.getAttribute('hx-target') || '') === '#wall-view')"
        ".map(e => e.getAttribute('hx-get')))"
    )
    async with page_in_chrome(
        house, house.member("Erin"), "body", width=width, height=height
    ) as tab:
        # AP5: on someone's own phone Settings draws nothing here: it goes to the website.
        waiting, seen = [], {shape("/wall/mine")}
        for name in ("today", "lists", "people"):
            await go(tab, f"/wall?tab={name}")
            assert await tab.value("document.documentElement.dataset.shape.startsWith('phone')")
            if over := await wide(tab):
                found[f"the {name} tab"] = over
            waiting += json.loads(await tab.value(links))
        await go(tab, "/wall?tab=today")
        while waiting:
            path = waiting.pop(0)
            if shape(path) in seen:
                continue
            seen.add(shape(path))
            await tab.value(
                "window.landed = false; document.body.addEventListener('htmx:afterSettle',"
                " () => { window.landed = true; }, {once: true});"
                f"htmx.ajax('GET', {json.dumps(path)}, '#wall-view'); true"
            )
            assert await until(lambda: tab.value("window.landed")), path
            view = "document.getElementById('wall-view')"
            await tab.value(f"{view}.querySelectorAll('details').forEach(d => d.open = true)")
            if over := await wide(tab, view):
                found[path] = over
            if width < height and (under := await tab.value(LAST)):
                found[f"{path}, at its end"] = [under]
            waiting += json.loads(await tab.value(links))
    assert len(seen) >= 9, sorted(seen)
    assert found == {}, json.dumps(found, indent=1)


@pytest.mark.parametrize(("width", "height"), PHONES)
async def test_the_wall_at_night_and_santas_fit_a_phone(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_travel: FakeTravel,
    width: int, height: int,
) -> None:  # fmt: skip
    """What an ordinary morning doesn't show: Christmas Eve's card (bug #368) and tracker,
    and the night screen."""
    async with with_santa(family, fake_telegram, fake_travel) as s:
        santa_at(eve(18, 5))
        clock.resume()
        async with page_in_chrome(s, s.member("Erin"), "body", width=width, height=height) as tab:
            await go(tab, "/wall")
            assert await tab.value("!!document.querySelector('.wall-santa')")
            assert await wide(tab) == []
            await tab.value("document.querySelector('.wall-santa').click(); true")
            assert await until(lambda: tab.value("!!document.querySelector('.santa-view')"))
            assert await wide(tab, "document.getElementById('wall-view')") == []
            clock.freeze(eve(23, 50))
            clock.resume()
            await go(tab, "/wall")
            assert await tab.value("!!document.querySelector('.wall-night')")
            assert await wide(tab) == []


async def test_a_recipe_the_cook_screen_and_the_body_double_fit_a_phone(
    scenario: Scenario,
) -> None:
    clock.unfreeze()
    cookbook.load(scenario.app.services)
    erin, cooking = scenario.member("Erin"), scenario.app.services.get(keys.cooking)
    lasagna = next(r for r in cooking.recipes.all() if r.name == "Lasagna")
    async with page_in_chrome(scenario, erin, "body", width=390, height=844) as tab:
        for path in ("/recipes", f"/recipes/{lasagna.id}"):
            await go(tab, path)
            await tab.value("document.querySelectorAll('details').forEach(d => d.open = true)")
            for width, height in PHONES:
                await resize(tab, width, height)
                assert await wide(tab) == [], (path, width)

    scenario.primary.queue_structured(
        lines(["bechamel sauce", "olive oil", "onion", "peeled tomatoes", "lasagna sheets",
               "parsley"])
    )  # fmt: skip
    session = await cooking.start(erin, lasagna)
    scenario.primary.queue_structured({"jobs": []})
    for action in ("next", "next"):
        await cooking.advance(session, action)
    async with page_in_chrome(scenario, erin, ".cook-moves", width=390, height=844) as tab:
        for width, height in PHONES:
            await resize(tab, width, height)
            assert await wide(tab) == [], ("cook", width)
    await cooking.advance(session, "stop")

    board = scenario.app.services.get(core_keys.taskboard)
    mail = await board.create(erin, "Sort the mail and pay the water bill", "errand", 3)
    await board.update(mail.id, erin, steps=list(MAIL))
    double = scenario.app.services.get(keys.body_double)
    await double.start(erin, mode=GUIDED, task=board.get(mail.id))
    async with page_in_chrome(scenario, erin, "body", width=390, height=844) as tab:
        assert await until(lambda: tab.value("!!document.querySelector('.session-moves')"))
        for width, height in PHONES:
            await resize(tab, width, height)
            assert await wide(tab) == [], ("body double", width)
