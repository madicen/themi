"""SY2 in a real browser: a story on the wall and on the website's Stories page, a page at a time,
by touch and by keyboard, on every size of screen.

    LOOK_OUT=/tmp/look .venv/bin/python -m pytest tests/integration/test_stories_screen.py

saves what it saw there."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.chrome import CHROME, site_in_chrome, until
from tests.fixtures.family import SeededFamily
from tests.fixtures.new_year import eve, go, with_new_year
from tests.fixtures.santa import eve as santa_eve
from tests.fixtures.santa import with_santa
from tests.pictures.readme import shot
from themi_home import keys
from themi_home.story_book import BUILT_IN

pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")

OPEN = "document.querySelectorAll('#wall-view .story-view, [data-story-place] .story-view').length"
PAGE = "document.querySelector('.story-view [data-story-page]:not([hidden])').textContent.trim()"
TAP = "document.querySelector('%s').click(); true"
SNAIL = TAP % '[hx-get^="/wall/view/story/snail"]'
# the choosing is there, and htmx has seen to its buttons
READY = "'htmx-internal-data' in (document.querySelector('.story-choices button') || {})"
SIZES = {"portrait": (1080, 1920), "landscape": (1920, 1080), "phone": (390, 844),
         "phone-wide": (844, 390)}  # fmt: skip


async def seen(tab: Any, expression: str) -> None:
    assert await until(lambda: tab.value(expression)), expression


async def key(tab: Any, name: str) -> None:
    await tab.value(
        "document.activeElement.dispatchEvent(new KeyboardEvent('keydown', "
        f"{{key: {json.dumps(name)}, bubbles: true, cancelable: true}})); true"
    )


async def look(tab: Any, name: str, width: int, height: int) -> None:
    if out := os.environ.get("LOOK_OUT"):
        Path(out).mkdir(parents=True, exist_ok=True)
        (Path(out) / f"{name}.png").write_bytes(await shot(tab, width, height))


async def sized(tab: Any, width: int, height: int) -> None:
    await tab.call("Emulation.setDeviceMetricsOverride", width=width, height=height,
                   deviceScaleFactor=1, mobile=False)  # fmt: skip


async def chosen(tab: Any) -> None:
    await tab.value("htmx.ajax('GET', '/wall/view/stories', '#wall-view'); true")
    await seen(tab, READY)


async def test_the_morning_a_tap_and_the_end(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_new_year(family, fake_telegram) as s:
        go(eve(6, 20, day=1))
        kept = s.app.services.get(keys.stories)
        for story in BUILT_IN[2:]:  # two left: the chooser, not straight to one
            kept.put(s.member("Erin"), story.key, on_wall=False)
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            await seen(tab, "!!document.querySelector('.ny-story')")
            await tab.value(  # the wall's two minutes awake are up when the test says so
                "nods = []; setTimeout = (was => (f, ms) =>"
                " ms === 120000 ? -nods.push(f) : was(f, ms))(setTimeout); true"
            )
            await tab.value("""(() => { for (const t of ['pointerdown', 'pointerup', 'click'])
              document.body.dispatchEvent(new PointerEvent(t, {bubbles: true, cancelable: true}));
              document.querySelector('.ny-story').click(); return true; })()""")
            await seen(tab, READY)
            assert await tab.value("document.querySelectorAll('.story-choices button').length") == 2
            await tab.value(SNAIL)
            await seen(tab, f"{OPEN} === 1 && {PAGE}.startsWith('Snail woke up')")
            # the night screen doesn't take it back while it's being read
            await tab.value("nods[0](); true")
            await seen(tab, "!!document.elementFromPoint(innerWidth / 2, innerHeight - 100)"
                            ".closest('#wall-view .story-view')")  # fmt: skip
            pages = await tab.value("document.querySelectorAll('[data-story-page]').length")
            for _ in range(pages - 1):
                await tab.value(TAP % "[data-story-on]")
            assert await tab.value(PAGE) == "The end."
            await tab.value(TAP % "[data-story-on]")
            await seen(tab, f"{OPEN} === 0 && !!document.querySelector('.ny-morning')")


async def test_the_keys_and_back(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with (
        with_new_year(family, fake_telegram) as s,
        site_in_chrome(s.app, s.member("Erin"), "/stories") as tab,
    ):
        await tab.value(TAP % "#story-fox a.primary")
        await seen(tab, f"{OPEN} === 1")
        assert await tab.value("location.pathname") == "/stories"
        first = await tab.value(PAGE)
        assert await tab.value("document.querySelector('[data-story-back]').disabled")
        await key(tab, "ArrowRight")
        await key(tab, " ")
        third = await tab.value(PAGE)
        await key(tab, "ArrowLeft")
        await key(tab, "ArrowLeft")
        assert await tab.value(PAGE) == first != third
        await key(tab, "Escape")
        await seen(tab, f"{OPEN} === 0")
        assert await tab.value("document.activeElement.closest('#story-fox') !== null")


async def test_a_page_of_its_own(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with (
        with_new_year(family, fake_telegram) as s,
        site_in_chrome(s.app, s.member("Erin"), "/stories/duck/read") as tab,
    ):
        await seen(tab, f"{PAGE}.startsWith('Duck found')")
        await key(tab, "Escape")
        await seen(tab, "location.pathname === '/stories'")


async def test_an_alert_is_over_it(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with with_new_year(family, fake_telegram) as s:
        go(eve(10, day=2))
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            await chosen(tab)
            await tab.value(TAP % ".story-choices button")
            await seen(tab, f"{OPEN} === 1")
            layers = await tab.value(
                "['#wall-view', '#wall-alerts'].map(q => Number(getComputedStyle("
                "document.querySelector(q)).zIndex)).join()"
            )
            assert layers == "9,10"


@pytest.mark.parametrize("shape", SIZES)
async def test_it_fits_every_shape(
    family: SeededFamily, fake_telegram: FakeTelegram, shape: str
) -> None:
    width, height = SIZES[shape]
    async with with_new_year(family, fake_telegram) as s:
        go(eve(8, 30, day=1))
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            await sized(tab, width, height)
            await seen(tab, f"document.documentElement.dataset.shape === '{shape}'")
            await seen(tab, "!!document.querySelector('.ny-story')")
            await look(tab, f"morning-{shape}", width, height)
            assert await tab.value(
                "[...document.querySelectorAll('.ny-am-foot button')].every(b =>"
                " b.scrollWidth <= b.clientWidth)"
            )
            await chosen(tab)
            await look(tab, f"choose-{shape}", width, height)
            boxes = json.loads(await tab.value(
                "JSON.stringify([...document.querySelectorAll('.story-choices button')]"
                ".map(b => b.getBoundingClientRect()))"
            ))  # fmt: skip
            assert len(boxes) == 4
            assert all(b["bottom"] <= height and b["right"] <= width for b in boxes)
            assert all(b["height"] >= 64 and b["width"] >= 64 for b in boxes)
            for story in BUILT_IN:  # every page of each fits without scrolling
                await tab.value(
                    f"htmx.ajax('GET', '/wall/view/story/{story.key}', '#wall-view'); true"
                )
                await seen(tab, f"!!document.querySelector('.telling[data-story={story.key}]')")
                await look(tab, f"{story.key}-{shape}", width, height)
                over = await tab.value("""(() => {
                  const words = document.querySelector('[data-story-on]'), over = [];
                  const pages = document.querySelectorAll('[data-story-page]').length;
                  for (let n = 1; n < pages; n++) {
                    if (words.scrollHeight > words.clientHeight + 1) over.push(n);
                    document.querySelector('[data-story-next]').click();
                  }
                  return over.join(); })()""")
                assert over == "", story.key
            await tab.value(TAP % "[data-story-back]")  # off "The end.", which has no Pause
            buttons = json.loads(await tab.value(
                "JSON.stringify([...document.querySelector('#wall-view')"
                ".querySelectorAll('.story-x, .story-foot button')]"
                ".map(b => b.getBoundingClientRect()))"
            ))  # fmt: skip
            assert all(b["width"] >= 64 and b["height"] >= 64 for b in buttons), buttons
            assert all(b["bottom"] <= height and b["right"] <= width for b in buttons)


@pytest.mark.parametrize("shape", SIZES)
async def test_christmas_mornings_three_buttons_fit(
    family: SeededFamily, fake_telegram: FakeTelegram, shape: str
) -> None:
    width, height = SIZES[shape]
    async with with_santa(family, fake_telegram) as s:
        go(santa_eve(0, 30, day=25))
        await s.app.services.get(keys.santa).side.asked(s.member("Erin"), "been", "Santa")
        s.app.store.set_household_value("santa", "up_at", "08:00")
        go(santa_eve(8, 10, day=25))
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            await sized(tab, width, height)
            await seen(tab, f"document.documentElement.dataset.shape === '{shape}'")
            await seen(tab, "!!document.querySelector('.morning-story')")
            await look(tab, f"christmas-{shape}", width, height)
            assert await tab.value(
                "[...document.querySelectorAll('.morning-foot button')].every(b =>"
                " b.scrollWidth <= b.clientWidth)"
            )


async def test_the_button_on_any_day(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    """SY6: among the buttons at the top, in their style and on their row, on every size of
    screen; a tap opens the choosing."""
    button = '.wall-asks [hx-get="/wall/view/stories"]'
    async with with_new_year(family, fake_telegram) as s:
        go(eve(13, day=3))
        s.app.store.set_household_value("stories", "any_day", True)
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            for top in ("words", "icons"):
                s.app.store.set_household_value("wall", "top_buttons", top)
                for name, (width, height) in SIZES.items():
                    await sized(tab, width, height)
                    await tab.value("window.before = 1; location.reload(); true")
                    there = f"'htmx-internal-data' in (document.querySelector('{button}') || {{}})"
                    await seen(tab, f"!window.before && {there} && innerWidth === {width}")
                    await look(tab, f"any-day-{top}-{name}", width, height)
                    row = json.loads(await tab.value(
                        "JSON.stringify([...document.querySelectorAll('.wall-asks > *')]"
                        ".filter(b => b.offsetWidth).map(b => {"
                        " const r = b.getBoundingClientRect(), c = getComputedStyle(b);"
                        " return [r.top, r.height, c.backgroundColor,"
                        " c.color, r.left >= 0 && r.right <= innerWidth,"
                        " b.scrollWidth <= b.clientWidth, b.innerText.trim(),"
                        " b.firstElementChild.getBoundingClientRect().width]; }))"
                    ))  # fmt: skip
                    assert len(row) >= 3, name
                    assert all(r[:4] == row[0][:4] and r[4] and r[5] for r in row), (name, row)
                    assert len({r[7] for r in row}) == 1, (name, row)  # no icon squeezed
                    assert top == "words" or not any(r[6] for r in row), (name, row)
                    wide = "document.documentElement.scrollWidth <= innerWidth"
                    assert await tab.value(wide), name
            await tab.value(TAP % button)
            await seen(tab, READY)
            assert await tab.value(OPEN) == 0
