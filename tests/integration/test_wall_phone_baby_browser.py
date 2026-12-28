"""F94 (Michael, 2026-12-15): the baby card on the wall's phone layout, which hides the columns
the card was drawn in, and sized for a phone at night. F97 (Michael, 2026-12-16): by day it's on
the People tab's Together page, as a frame has it in Together, and not on Today. In a real
headless Chrome, upright and sideways. Skipped without Chrome."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from tests.integration.test_session_page_browser import CHROME, Tab, page_in_chrome, until
from tests.integration.test_wall_baby_card_browser import FONTS, MISFITS
from tests.integration.test_wall_night import at
from tests.integration.test_wall_phone_browser import drawn, rect, shown
from tests.integration.test_wall_screen import screen, wall
from tests.scenarios.harness import Scenario
from tests.scenarios.test_baby import allie_as_a_baby, baby_logs
from themi import clock

__all__ = ["wall"]  # the fixture
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")
UPRIGHT, SIDEWAYS = (360, 740), (740, 360)


def misfits(card: str, tall: int) -> str:
    return MISFITS.replace("#wall-columns .wall-baby", card).replace(">= 130", f">= {tall}")


def logged(s: Scenario) -> int:
    """Allie's card at its longest, past Undo."""
    allie = allie_as_a_baby(s)
    logs, now = baby_logs(s), clock.now()
    logs.log(allie.id, "feed", {"amount": "4.5oz"}, at=now - timedelta(minutes=12))
    logs.log(allie.id, "diaper", {"diaper": "wet"}, at=now - timedelta(minutes=10))
    logs.log(allie.id, "wake", at=now - timedelta(hours=11, minutes=45))
    clock.advance(timedelta(minutes=11))
    return allie.id


async def open_together(tab: Tab) -> None:
    """The People tab, then Together, as a finger does it."""
    await tab.value("document.querySelector('.wall-tab[data-tab=people]').click(); true")
    assert await until(lambda: tab.value("!!document.querySelector('#wall-view .sheet-person')"))
    await tab.value("document.querySelector('.wall-who-pick[data-who=together]').click(); true")
    wired = "!!(document.querySelector('#wall-view #wall-baby') || {})['htmx-internal-data']"
    assert await until(lambda: tab.value(wired))  # drawn, and htmx has its poll


@pytest.mark.parametrize("font", FONTS)
@pytest.mark.parametrize("width, height", [UPRIGHT, SIDEWAYS])
async def test_f97_the_card_is_on_the_phones_together_page(
    wall: Scenario, width: int, height: int, font: str
) -> None:
    at(wall, 12, 50)
    logged(wall)
    page = await screen(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=width, height=height) as tab:
        await drawn(tab, page)
        await tab.value(f"document.body.style.fontFamily = {json.dumps(font)}; true")
        assert not await shown(tab, "#wall-baby")  # not on Today
        await open_together(tab)
        assert await shown(tab, "#wall-view #wall-baby")
        card = await rect(tab, "#wall-baby .wall-baby")
        lists = await rect(tab, "#wall-view .page-pair")
        assert 0 < card["bottom"] <= lists["top"]  # over the lists, as at the column's top
        assert card["left"] >= 0 and card["right"] <= width
        assert await tab.value(misfits("#wall-baby .wall-baby", 130)) == ""
        # it keeps itself up to date there, and goes with the page
        await tab.value("window.polls = []; htmx.trigger(document.body, 'wall-refresh'); true")
        assert await until(lambda: tab.value("window.polls.includes('wall-baby')"))
        erin = wall.member("Erin").id
        await tab.value(
            f"document.querySelector('.wall-who-pick[data-who=\"{erin}\"]').click(); true"
        )
        assert await until(
            lambda: tab.value("!!document.querySelector('#wall-view .sheet-person')")
        )
        assert not await shown(tab, "#wall-baby")


async def tap(tab: Tab, which: str) -> None:
    """Taps a button on the phone's card once htmx has wired it: for a moment after a swap
    it's drawn but a tap does nothing, and a slow runner (CI's coverage) tapped it then."""
    button = f"[...document.querySelectorAll('#wall-baby button')].find(b => b.{which})"
    wired = f"(b => !!b && !!(b.form || b)['htmx-internal-data'])({button})"  # or its form
    assert await until(lambda: tab.value(wired))
    await tab.value(f"{button}.click(); true")


async def test_f94_a_tap_on_the_phone_asks_and_logs_in_place(wall: Scenario) -> None:
    child = logged(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=390, height=844) as tab:
        await tab.value(
            "window.location.href = '/wall?tab=people&who=together'; true"
        )  # her session
        words = "document.querySelector('#wall-baby').innerText"
        await tap(tab, "ariaLabel === 'Log a feed'")
        assert await until(lambda: tab.value(f"{words}.includes('How much?')"))
        assert await tab.value("document.querySelector('#wall-baby [data-hold-for]') !== null")
        # F95: the slider moved, as a finger does it; the button says what it will log
        await tab.value(
            "var ounces = document.querySelector('#wall-baby input[name=ounces]'); ounces.value ="
            " 5.5; ounces.dispatchEvent(new Event('input', {bubbles: true})); true"
        )
        assert await tab.value("ounces.style.getPropertyValue('--at')") == str(4.5 / 7)
        await tap(tab, "innerText.trim() === 'Log 5.5oz'")
        assert await until(lambda: tab.value(f"{words}.includes('5.5oz feed')"))
    last = baby_logs(wall).last(child, "feed")
    assert last is not None and last.logged_by == wall.member("Erin").id  # whose phone it is


async def test_f94_the_frame_doesnt_show_or_fetch_the_phones_card(wall: Scenario) -> None:
    logged(wall)
    page = await screen(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await drawn(tab, page)
        await tab.value(
            "htmx.ajax('GET', '/wall/view/together',"
            " {target: '#wall-view', swap: 'innerHTML'}); true"
        )  # F97: the same page opens over a frame, whose column has the card
        assert await until(lambda: tab.value("!!document.querySelector('#wall-view #wall-baby')"))
        assert not await shown(tab, "#wall-baby")
        assert await shown(tab, "#wall-columns .wall-baby")
        await tab.value("window.polls = []; htmx.trigger(document.body, 'wall-refresh'); true")
        assert await until(lambda: tab.value("window.polls.includes('wall-columns')"))
        assert not await tab.value("window.polls.includes('wall-baby')")


@pytest.mark.parametrize("font", FONTS)
@pytest.mark.parametrize("width, height", [UPRIGHT, SIDEWAYS])
async def test_f94_at_night_the_card_fits_a_phone(
    wall: Scenario, width: int, height: int, font: str
) -> None:
    at(wall, 23, 33)
    logged(wall)
    page = await screen(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=width, height=height) as tab:
        await drawn(tab, page)
        await tab.value("document.body.classList.add('night'); true")
        await tab.value(f"document.body.style.fontFamily = {json.dumps(font)}; true")
        card = await rect(tab, "#wall-night .wall-baby")
        tabs = await rect(tab, ".wall-tabs")  # at the foot, or sideways a rail down the left
        left, foot = (tabs["right"], height) if width > height else (0, tabs["top"])
        assert card["left"] >= left and card["right"] <= width
        assert card["top"] >= 0 and card["bottom"] <= foot
        assert (await rect(tab, ".night-hint"))["bottom"] <= foot or width > height
        assert await tab.value(misfits("#wall-night .wall-baby", 260)) == ""


@pytest.mark.parametrize("font", FONTS)
@pytest.mark.parametrize("width, height", [UPRIGHT, SIDEWAYS])
async def test_kb11_the_card_opens_on_a_phone(
    wall: Scenario, width: int, height: int, font: str
) -> None:
    child = logged(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=width, height=height) as tab:
        await tab.value(
            "window.location.href = '/wall?tab=people&who=together'; true"
        )  # her session
        words = "document.querySelector('#wall-baby').innerText"
        await tap(tab, "classList.contains('wall-baby-who')")
        assert await until(lambda: tab.value(f"{words}.includes('when it happened')"))
        await tap(tab, "ariaLabel === '30 min ago'")
        assert await until(lambda: tab.value(f"{words}.includes('30 min ago')"))
        await tab.value(f"document.body.style.fontFamily = {json.dumps(font)}; true")
        assert await tab.value(misfits("#wall-baby .wall-baby", 480)) == ""
        await tap(tab, "classList.contains('wall-baby-facts')")
        assert await until(lambda: tab.value(f"!{words}.includes('15 min')"))
        assert await tab.value(misfits("#wall-baby .wall-baby", 130)) == ""
    assert baby_logs(wall).undoable(child) is None  # nothing was logged


async def test_kb13_welcome_back_is_counted_and_saved(wall: Scenario) -> None:
    child, logs = logged(wall), baby_logs(wall)
    logs.log(child, "away", {"place": "daycare"}, at=clock.now() - timedelta(hours=5))
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=390, height=844) as tab:
        await tab.value(
            "window.location.href = '/wall?tab=people&who=together'; true"
        )  # her session
        await tap(tab, 'ariaLabel === "She\'s back home"')
        words = "document.querySelector('#wall-baby').innerText"
        assert await until(lambda: tab.value(f"{words}.includes('Welcome back')"))
        said = await tab.value(
            """(function () {
              function tap(name, by, times) {
                var row = document.querySelector('input[name=' + name + ']').parentNode;
                while (times--) row.querySelector('[data-by="' + by + '"]').click();
                return row.querySelector('output').textContent + '=' +
                  row.querySelector('input').value;
              }
              return [tap('slept', 1, 3), tap('fed', 1, 2), tap('fed', -1, 5),
                      tap('dirty', 1, 1)].join(' ');
            })()"""
        )
        assert said == "1h 30m=90 2=2 \u2013= 1=1"
        assert await tab.value(misfits("#wall-baby .wall-baby", 480)) == ""
        await tap(tab, "innerText.trim() === 'Save'")
        assert await until(lambda: tab.value(f"{words}.includes('Awake')"))
    home = logs.last(child, "home")
    assert home is not None and home.details == {"slept": "90", "dirty": "1"}
