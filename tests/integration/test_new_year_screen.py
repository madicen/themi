"""NY2 in a real browser: the countdown from the banner, the ball coming down, and the ball drop
that opens itself, once, unless it's been closed on that frame."""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.chrome import site_in_chrome, until
from tests.fixtures.family import SeededFamily
from tests.fixtures.new_year import chosen, eve, go, with_new_year
from themi import clock

BIG = "(document.querySelector('.ny-view [data-ny=big]') || {}).textContent"
PHASE = "(document.querySelector('.ny-view') || {dataset: {}}).dataset.phase"
OPEN = "document.querySelectorAll('.ny-view').length"
CLOSE = "document.querySelector('.ny-view .ny-x').click(); true"


async def seen(tab: Any, expression: str) -> None:
    assert await until(lambda: tab.value(expression)), expression


async def test_the_banner_a_tap_and_a_grown_ups_word(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_new_year(family, fake_telegram) as s:
        go(eve(18, 17, 42))
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            # a frame whose own clock is ten minutes wrong counts the same
            await tab.value("Date.now = (was => () => was() + 600000)(Date.now); true")
            await seen(tab, "!!document.querySelector('.wall-ny')")
            await tab.value("document.querySelector('.wall-ny').click(); true")
            await seen(tab, f"/^42:1[0-8]$/.test({BIG})")
            assert await tab.value(PHASE) == "before"
            # the server's time moves on: the page is put right when it's looked at again
            go(eve(18, 59, 30))
            await tab.value("document.dispatchEvent(new Event('visibilitychange')); true")
            await seen(tab, f"{PHASE} === 'falling' && /^(30|2[0-9])$/.test({BIG})")
            await tab.value(CLOSE)
            await seen(tab, f"{OPEN} === 0")
            assert await polled(tab) == 0  # closed here: it doesn't come back by itself
            await tab.value("document.querySelector('.wall-ny').click(); true")
            await seen(tab, f"{OPEN} === 1")  # but the banner opens it again
            assert await polled(tab) == 1  # and never two


async def test_it_opens_by_itself_and_lands(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_new_year(family, fake_telegram) as s:
        go(eve(18, 57, 57))
        clock.resume()
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            await seen(tab, f"{OPEN} === 1")  # at 6:58, not at the next minute's poll
            assert await tab.value("!!document.querySelector('#wall-new_year_ball .ny-view')")
            clock.freeze(eve(18, 59, 57))
            clock.resume()
            await tab.value("document.dispatchEvent(new Event('visibilitychange')); true")
            await seen(tab, f"{PHASE} === 'landed'")
            assert await tab.value(BIG) == "2027"
            assert "Happy New Year!" in await tab.value(
                "document.querySelector('[data-ny=said]').textContent"
            )
            assert await tab.value(
                "document.querySelector('.ny-view [data-ny=ball]').getAttribute('transform')"
            ) == "translate(540 1132.0)"  # fmt: skip


PRESS = """(q => { const el = document.querySelector(q);
  for (const type of ['pointerdown', 'pointerup'])
    el.dispatchEvent(new PointerEvent(type, {bubbles: true, cancelable: true}));
  el.click(); return true; })('%s')"""
ASLEEP = "document.body.matches('.night:not(.awake)')"
MORNING = "getComputedStyle(document.querySelector('.ny-morning')).display"


async def test_midnight_over_the_night_screen_closes_without_waking_it(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    """NY6"""
    async with with_new_year(family, fake_telegram) as s:
        go(eve(0, 0, 20, day=1))
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            await seen(tab, f"{ASLEEP} && {OPEN} === 1 && {PHASE} === 'landed'")
            assert await tab.value(
                "!!document.elementFromPoint(innerWidth / 2, innerHeight / 3).closest('.ny-night')"
            )
            await tab.value(PRESS % ".ny-view [data-ny=up]")
            assert await tab.value(f"{ASLEEP} && {OPEN} === 1")
            await tab.value(PRESS % ".ny-view .ny-x")
            await seen(tab, f"{OPEN} === 0")
            assert await tab.value(ASLEEP)


async def test_the_morning_comes_with_a_touch(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    """NY6"""
    async with with_new_year(family, fake_telegram) as s:
        go(eve(6, 20, day=1))
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            await seen(tab, f"{ASLEEP} && !!document.querySelector('.ny-morning')")
            assert await tab.value(MORNING) == "none"
            await tab.value(PRESS % "body")
            await seen(tab, f"{MORNING} === 'block'")
            await tab.value("document.querySelector('.ny-again').click(); true")
            await seen(tab, f"{OPEN} === 1 && {PHASE} === 'landed'")
            await tab.value(CLOSE)
            await seen(tab, f"{OPEN} === 0")
            await tab.value("document.querySelector('.ny-close').click(); true")
            await seen(tab, "!document.querySelector('.ny-morning')")


async def test_a_second_one_opens_where_the_first_was_closed(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_new_year(family, fake_telegram, drops_at="18:30") as s:
        go(eve(18, 30, 5))
        await s.run_periodic("new_year.word")
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            await seen(tab, f"{OPEN} === 1 && {PHASE} === 'landed'")
            await tab.value(CLOSE)
            await seen(tab, f"{OPEN} === 0")
            go(eve(18, 55))
            chosen(s, drops_at="19:15")
            await s.run_periodic("new_year.word")
            assert await polled(tab) == 0
            go(eve(19, 14, 30))
            assert await polled(tab) == 1
            assert await tab.value(PHASE) == "falling"


# the first answer about the ball is held back until `window.letGo()`
SLOW_FIRST = """window.asked = 0; window.fetch = (real => (url, o) => {
  const got = real(url, o);
  if (!String(url).includes('/new-year/ball') || window.asked++) return got;
  return got.then(r => new Promise(go => { window.letGo = () => go(r); }));
})(window.fetch); true"""


async def test_a_late_answer_doesnt_put_the_ball_back(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_new_year(family, fake_telegram) as s:
        go(eve(18, 17, 42))
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            await seen(tab, "!!document.querySelector('.wall-ny')")
            await tab.value(SLOW_FIRST)
            await tab.value("document.querySelector('.wall-ny').click(); true")
            await seen(tab, f"{PHASE} === 'before' && !!window.letGo")
            go(eve(18, 59, 30))
            await tab.value("document.dispatchEvent(new Event('visibilitychange')); true")
            await seen(tab, f"{PHASE} === 'falling'")
            await tab.value("window.letGo(); setTimeout(() => { window.late = 1; }, 300); true")
            await seen(tab, "window.late === 1")
            assert await tab.value(PHASE) == "falling"
            await tab.value(CLOSE)
            await seen(tab, f"{OPEN} === 0")
            assert await polled(tab) == 0


async def polled(tab: Any) -> int:
    """The layer's own poll, now; how many ball drops are open after it."""
    await tab.value(
        "window.polled = 0; htmx.ajax('GET', '/wall/part/new_year_ball', {target:"
        " '#wall-new_year_ball', swap: 'innerHTML'}).then(() => { window.polled = 1; }); true"
    )
    await seen(tab, "window.polled === 1")
    count: int = await tab.value(OPEN)
    return count


SIZES = {"portrait": (1080, 1920), "landscape": (1920, 1080), "phone": (390, 844),
         "phone-wide": (844, 390)}  # fmt: skip


@pytest.mark.parametrize("shape", SIZES)
async def test_it_fits_every_shape(
    family: SeededFamily, fake_telegram: FakeTelegram, shape: str
) -> None:
    width, height = SIZES[shape]
    async with with_new_year(family, fake_telegram) as s:
        go(eve(8, 10))  # "10 h 50": the longest it says
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            await tab.call("Emulation.setDeviceMetricsOverride", width=width, height=height,
                           deviceScaleFactor=1, mobile=False)  # fmt: skip
            await seen(tab, f"document.documentElement.dataset.shape === '{shape}'")

            async def boxes(*queries: str) -> list[dict[str, float]]:
                found: list[dict[str, float]] = json.loads(await tab.value(
                    f"JSON.stringify({json.dumps(queries)}.map(q =>"
                    " document.querySelector(q).getBoundingClientRect()))"
                ))  # fmt: skip
                return found

            card, today, said, when = await boxes(
                ".wall-ny", "#wall-today", ".ny-words", ".ny-when"
            )
            assert card["left"] >= 0 and card["right"] <= width
            assert card["bottom"] <= today["top"]
            assert said["right"] <= when["left"] and when["right"] <= card["right"]
            await tab.value("document.querySelector('.wall-ny').click(); true")
            await seen(tab, f"/^10:4\\d:\\d\\d$/.test({BIG})")
            view, board, big, close = await boxes(
                ".ny-view", ".ny-board", "[data-ny=big]", ".ny-view .ny-x"
            )
            assert view["bottom"] <= height
            assert big["left"] >= board["left"] and big["right"] <= board["right"]
            assert board["bottom"] <= view["bottom"] and close["right"] <= width
            if shape == "phone":
                [tabs] = await boxes(".wall-tabs")
                assert view["bottom"] <= tabs["top"] + 1


# ----- NY3: the fireworks --------------------------------------------------------------------

UP = "document.querySelector('.ny-view [data-ny=up]')"
LIT = (  # how much of the sky has something in it
    "(c => { if (!c || c.width < 2) return 0; const d = c.getContext('2d')"
    ".getImageData(0, 0, c.width, c.height).data; let n = 0;"
    " for (let i = 3; i < d.length; i += 4) if (d[i]) n++; return n; })"
    "(document.querySelector('.ny-view [data-ny=sky]'))"
)


async def test_the_show_and_a_tap_on_the_sky(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_new_year(family, fake_telegram) as s:
        go(eve(19, 1))  # opened in the middle of it
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            await tab.value(
                "window.shows = []; (send => { ThemiShow.prototype.send = function (x, y) {"
                " window.shows.push([x, y]); return send.call(this, x, y); }; })"
                "(ThemiShow.prototype.send); true"
            )
            await tab.value(
                "window.heard = []; themiWallSound = (url, level) => heard.push([url, level]); true"
            )
            await seen(tab, f"{LIT} > 500")
            await seen(tab, "heard.length > 0")  # a pop with a burst, as loud as the alerts at most
            assert await tab.value(
                "heard.every(h => /pops\\/pop-[123]\\.m4a/.test(h[0]) && h[1] > 0.5 && h[1] <= 1)"
            )
            assert await tab.value(f"getComputedStyle({UP}).display") != "none"
            await tab.value(f"{UP}.click(); true")
            box = json.loads(await tab.value(
                "JSON.stringify(document.querySelector('.ny-view').getBoundingClientRect())"
            ))  # fmt: skip
            await tab.tap(box["left"] + box["width"] / 2, box["height"] / 3)
            await seen(tab, "window.shows.length === 2")
            sent = json.loads(await tab.value("JSON.stringify(window.shows)"))
            assert sent[0] == [None, None]
            assert sent[1][0] == pytest.approx(540, abs=2) and 0 < sent[1][1] < 1000
            # its time's up: the last ones finish, and the wall's back
            go(eve(19, 5))
            await tab.value("document.dispatchEvent(new Event('visibilitychange')); true")
            await tab.value(CLOSE)
            await seen(tab, f"{OPEN} === 0 && !document.querySelector('.wall-ny')")


async def test_reduced_motion_is_a_picture(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_new_year(family, fake_telegram) as s:
        go(eve(18, 59, 50))
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            await tab.call("Emulation.setEmulatedMedia", features=[
                {"name": "prefers-reduced-motion", "value": "reduce"}])  # fmt: skip
            await tab.value(
                "window.steps = 0; ThemiShow.prototype.step = () => { window.steps++; }; true"
            )
            go(eve(19, 0, 5))
            await tab.value("document.dispatchEvent(new Event('visibilitychange')); true")
            await seen(tab, f"{LIT} > 500")
            sky = "document.querySelector('.ny-view [data-ny=sky]').toDataURL().length"
            was = await tab.value(sky)
            await tab.value(f"{UP}.click(); true")
            assert await tab.value(sky) != was
            assert await tab.value("window.steps") == 0


async def test_it_closes_itself_when_the_show_is_done(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_new_year(family, fake_telegram) as s:
        go(eve(19, 4, 55))
        clock.resume()
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            await seen(tab, f"{PHASE} === 'landed'")
            assert await until(lambda: tab.value(f"{OPEN} === 0"), seconds=20)
