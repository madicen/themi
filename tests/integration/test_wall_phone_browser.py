"""WL12 (Michael, 2026-12-03): the wall's phone tabs in a real headless Chrome, with htmx and
the wall's own scripts: the tab bar stays at the foot while the page scrolls; tapping Lists
and People switches in place, with no reload, and the address follows; a hidden tab's parts
don't poll; sideways (844 x 390) the tabs are a rail down the left and Today is two columns;
turning the phone keeps the tab and whose page People shows. Skipped without Chrome."""

from __future__ import annotations

import base64
import json
import os
import re
from datetime import datetime
from pathlib import Path

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fixtures.web import web_client
from tests.integration.test_session_page_browser import CHROME, Tab, page_in_chrome, until
from tests.integration.test_wall_alerts import PACIFIC, leaving, local, share
from tests.integration.test_wall_flow_browser import lists
from tests.integration.test_wall_screen import frame, step, task
from tests.integration.test_wall_shape_browser import size
from tests.integration.test_wall_views import get
from tests.scenarios.harness import Scenario
from tests.scenarios.test_triage import ERIN
from themi import clock

__all__ = ["leaving"]  # the fixture
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")


async def evening(s: Scenario, fake_gcal: FakeGcal, tab: str = "today") -> str:
    """Erin's day with three events, the evening's routine and lists; the wall's page at
    7:42 pm, on `tab`."""
    share(s)
    fake_gcal.add_event(ERIN, local(12), local(13, 30), summary="Lunch with Dad", location="")
    fake_gcal.add_event(ERIN, local(20), local(21), summary="Movie night", location="")
    fake_gcal.add_event(ERIN, local(9, day=23), local(10, day=23), summary="Dr. Wade", location="")
    for title in ("Cycle the dishwasher", "Take meds", "Cover the birdcage"):
        step(s, "Husband", "Evening", title)
    for n in range(12):
        await task(s, "Erin", f"Errand {n + 1}")
    lists(s)
    clock.advance(datetime(2026, 10, 21, 19, 42, tzinfo=PACIFIC) - clock.now())
    await s.run_periodic("calendar.busy")
    async with web_client(s) as client:
        await frame(s, client)
        page = (await client.get(f"/wall?tab={tab}")).text
    clock.resume()
    return page


async def drawn(tab: Tab, page: str) -> None:
    """The page in the tab with htmx and every wall script run, as the phone runs them."""
    names = ("htmx.min", "wall-shape", "wall-fit", "wall-flow", "wall")
    found = [re.search(rf'<script src="([^"]*/{n}\.js[^"]*)"', page) for n in names]
    assert all(found)
    srcs = [m.group(1) for m in found if m]
    html = re.search(r"<html[^>]*>", page)
    assert html is not None
    tab_ = re.search(r'data-tab="(\w+)"', html.group(0))
    assert tab_ is not None
    await tab.value(
        "document.documentElement.className = 'wall-root dark';"
        f"document.documentElement.setAttribute('data-tab', {json.dumps(tab_.group(1))});"
        f"document.documentElement.innerHTML = {json.dumps(page)};"
        "window.history.replaceState(null, '', '/wall');"
        "window.polls = []; document.addEventListener('htmx:beforeSend',"
        " e => window.polls.push(e.detail.elt.id));"
        f"window.srcs = {json.dumps(srcs)};"
        # the stylesheets first, as a real load runs a script only once the CSS before it
        # is in: what a script measures on load (the people row's scroll, its fades) needs
        # it, and a slow runner (CI) otherwise runs the scripts before the CSS arrives
        "Promise.all([...document.querySelectorAll('link[rel=stylesheet]')].map(l =>"
        " l.sheet ? 0 : new Promise(r => { l.onload = l.onerror = r; })))"
        ".then(() => (function next(i) { if (i >= srcs.length) { window.loaded = true; return; }"
        " var s = document.createElement('script'); s.src = srcs[i];"
        " s.onload = function () { next(i + 1); }; document.head.appendChild(s); })(0)); true"
    )
    assert await until(lambda: tab.value("window.loaded === true && !!window.htmx"))
    await tab.value(
        "window.themiWallFit.fitWall(document);"
        "window.themiWallFlow.start(document.querySelector('[data-flow]'));"
        "window.born = performance.timeOrigin; true"
    )


async def rect(tab: Tab, selector: str) -> dict[str, float]:
    found = await tab.value(
        f"JSON.stringify(document.querySelector({json.dumps(selector)}).getBoundingClientRect())"
    )
    return dict(json.loads(found))


async def shown(tab: Tab, selector: str) -> bool:
    return bool(await tab.value(
        f"(e => !!e && getComputedStyle(e).display !== 'none')"
        f"(document.querySelector({json.dumps(selector)}))"
    ))  # fmt: skip


async def test_the_tabs_switch_in_place_and_the_bar_stays_at_the_foot(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    page = await evening(leaving, fake_gcal)
    async with page_in_chrome(
        leaving, leaving.member("Erin"), "body", width=390, height=844
    ) as tab:
        await drawn(tab, page)
        assert await tab.value("document.documentElement.dataset.shape") == "phone"
        bar = await rect(tab, ".wall-tabs")
        assert bar["bottom"] == pytest.approx(844, abs=1) and bar["width"] == pytest.approx(
            390, abs=1
        )
        assert await shown(tab, ".wall-agenda") and not await shown(tab, ".wall-columns")
        assert not await shown(tab, ".wall-smalls")
        await tab.value("document.querySelector('.wall-tab[data-tab=lists]').click(); true")
        assert await until(lambda: shown(tab, ".wall-smalls"))
        assert not await shown(tab, "#wall-today")
        assert "tab=lists" in str(await tab.value("location.search"))
        assert (
            await tab.value("document.querySelector('.wall-tab[aria-current]').dataset.tab")
            == "lists"
        )
        # the page scrolls under the bar, which stays put
        await tab.value("document.querySelector('.wall-screen').scrollTop = 400; true")
        assert (await rect(tab, ".wall-tabs"))["bottom"] == pytest.approx(844, abs=1)
        await tab.value("document.querySelector('.wall-tab[data-tab=people]').click(); true")
        assert await until(lambda: tab.value("!!document.querySelector('#wall-view .wall-page')"))
        erin = leaving.member("Erin").id
        assert f"who={erin}" in str(await tab.value("location.search"))
        assert not await shown(tab, ".page-back") and await shown(tab, ".wall-people")
        # F73a: the page scrolls with the screen; at the end its last item clears the bar
        await tab.value(
            "(m => { m.scrollTop = m.scrollHeight; })(document.querySelector('.wall-screen')); true"
        )
        page_box = await rect(tab, "#wall-view .wall-page")
        assert page_box["bottom"] <= (await rect(tab, ".wall-tabs"))["top"] + 1
        await tab.value("document.querySelector('.wall-who-pick[data-who=together]').click(); true")
        assert await until(lambda: tab.value(
            "!!document.querySelector('#wall-view .wall-page[aria-label=Together]')"
        ))  # fmt: skip
        assert "who=together" in str(await tab.value("location.search"))
        await tab.value("document.querySelector('.wall-tab[data-tab=today]').click(); true")
        assert await until(
            lambda: tab.value("document.getElementById('wall-view').innerHTML === ''")
        )
        assert await tab.value("window.born === performance.timeOrigin"), "the page reloaded"


async def test_a_hidden_tabs_parts_dont_poll(leaving: Scenario, fake_gcal: FakeGcal) -> None:
    page = await evening(leaving, fake_gcal)
    async with page_in_chrome(
        leaving, leaving.member("Erin"), "body", width=390, height=844
    ) as tab:
        await drawn(tab, page)
        await tab.value("window.polls = []; htmx.trigger(document.body, 'wall-refresh'); true")
        assert await until(lambda: tab.value("window.polls.includes('wall-note')"))
        polled = json.loads(await tab.value("JSON.stringify(window.polls)"))
        assert "wall-smalls" not in polled and "wall-columns" not in polled
        await tab.value("document.querySelector('.wall-tab[data-tab=lists]').click(); true")
        await tab.value("window.polls = []; htmx.trigger(document.body, 'wall-refresh'); true")
        assert await until(lambda: tab.value("window.polls.includes('wall-smalls')"))
        polled = json.loads(await tab.value("JSON.stringify(window.polls)"))
        assert "wall-note" not in polled and "wall-columns" not in polled


async def test_sideways_the_tabs_are_a_rail_and_today_is_two_columns(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    page = await evening(leaving, fake_gcal)
    async with page_in_chrome(
        leaving, leaving.member("Erin"), "body", width=844, height=390
    ) as tab:
        await drawn(tab, page)
        assert await tab.value("document.documentElement.dataset.shape") == "phone-wide"
        rail = await rect(tab, ".wall-tabs")
        assert rail["left"] == 0 and rail["height"] == pytest.approx(390, abs=1)
        assert rail["width"] < 90
        today, week = await rect(tab, "#wall-today"), await rect(tab, "#wall-week")
        assert today["right"] <= week["left"] and today["left"] >= rail["right"]
        asks = await rect(tab, ".wall-asks")
        assert asks["top"] < today["top"]  # in the top line
        # People: the sections in two columns
        await tab.value("document.querySelector('.wall-tab[data-tab=people]').click(); true")
        assert await until(lambda: tab.value("!!document.querySelector('#wall-view .wall-page')"))
        cols = await tab.value(
            "getComputedStyle(document.querySelector("
            "'#wall-view .page-cols, #wall-view .page-pair'))"
            ".gridTemplateColumns.split(' ').length"
        )
        assert cols == 2


async def test_turning_the_phone_keeps_the_tab_and_the_person(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    page = await evening(leaving, fake_gcal)
    husband = leaving.member("Husband").id
    async with page_in_chrome(
        leaving, leaving.member("Erin"), "body", width=390, height=844
    ) as tab:
        await drawn(tab, page)
        await tab.value("document.querySelector('.wall-tab[data-tab=people]').click(); true")
        await tab.value(
            f"document.querySelector('.wall-who-pick[data-who=\"{husband}\"]').click(); true"
        )
        assert await until(lambda: tab.value(
            "(document.querySelector('#wall-view .sheet-title') || {}).textContent"
            " === \"Husband's day\""
        ))  # fmt: skip
        await size(tab, 844, 390)
        assert await until(
            lambda: tab.value("document.documentElement.dataset.shape === 'phone-wide'")
        )
        assert await tab.value("document.documentElement.dataset.tab") == "people"
        assert await tab.value("document.querySelector('.wall-who-pick.on').dataset.who") == str(
            husband
        )
        assert (
            await tab.value("document.querySelector('#wall-view .sheet-title').textContent")
            == "Husband's day"
        )
        assert f"who={husband}" in str(await tab.value("location.search"))
        await size(tab, 390, 844)
        assert await until(lambda: tab.value("document.documentElement.dataset.shape === 'phone'"))
        assert await tab.value("!!document.querySelector('#wall-view .wall-page')")


WEATHER = (
    '<button type="button" class="wall-weather"><img src="data:," alt="" width="72" height="72">'
    '<span><span class="wall-high">59°</span><span class="wall-low">low 48° tonight</span>'
    "</span></button>"
)


# (320, 568): the smallest phone, where CI's wider font first wrapped the weather at 360
@pytest.mark.parametrize(("width", "height"), [(390, 844), (360, 780), (402, 874), (320, 568)])
async def test_bug_317_peoples_page_starts_under_the_switcher(
    leaving: Scenario, fake_gcal: FakeGcal, width: int, height: int
) -> None:
    """Michael's phone, People tab: the top bar is one line (the short date, the weather
    beside it), and the person's page starts under the Michael · Together · Erin switcher
    instead of covering it."""
    page = await evening(leaving, fake_gcal, tab="people")
    async with page_in_chrome(
        leaving, leaving.member("Erin"), "body", width=width, height=height
    ) as tab:
        await drawn(tab, page)
        await tab.value(
            "document.querySelector('.wall-date-short').textContent = 'Wed 30 Sep';"
            "document.querySelector('.wall-time').firstChild.textContent = '12:40';"
            "document.querySelector('.wall-top')"
            f".insertAdjacentHTML('beforeend', {json.dumps(WEATHER)});"
            "true"
        )
        assert await until(lambda: tab.value("!!document.querySelector('#wall-view .wall-page')"))
        assert not await shown(tab, ".wall-date") and await shown(tab, ".wall-date-short")
        time, weather = await rect(tab, ".wall-time"), await rect(tab, ".wall-weather")
        assert weather["top"] < time["bottom"], "the weather wrapped under the time"
        top = "document.querySelector('.wall-top')"
        assert await tab.value(f"{top}.scrollWidth <= {top}.clientWidth + 1"), "off the edge"
        high, low = await rect(tab, ".wall-high"), await rect(tab, ".wall-low")
        assert high["left"] == pytest.approx(low["left"], abs=1)  # not right-aligned
        people, page_box = await rect(tab, ".wall-people"), await rect(tab, "#wall-view .wall-page")
        assert page_box["top"] >= people["bottom"] - 1, "the page covers the switcher"
        for who in ("Erin", "Husband", "Together"):
            hit = await tab.value(
                "(p => { var r = p.getBoundingClientRect();"
                " var e = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);"
                " return !!e && !!e.closest('.wall-people'); })"
                "([...document.querySelectorAll('.wall-who-pick')]"
                f".find(p => p.textContent.trim() === {json.dumps(who)}))"
            )
            assert hit, f"{who} is covered"
        # the page scrolls with the screen, and the tab bar stays at the foot
        await tab.value("document.querySelector('.wall-screen').scrollTop = 300; true")
        assert (await rect(tab, ".wall-tabs"))["bottom"] == pytest.approx(height, abs=1)
        assert (await rect(tab, "#wall-view .wall-page"))["top"] < page_box["top"]


async def test_bug_317_sideways_the_switcher_and_page_dont_overlap(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    page = await evening(leaving, fake_gcal, tab="people")
    async with page_in_chrome(
        leaving, leaving.member("Erin"), "body", width=844, height=390
    ) as tab:
        await drawn(tab, page)
        assert await until(lambda: tab.value("!!document.querySelector('#wall-view .wall-page')"))
        people, page_box = await rect(tab, ".wall-people"), await rect(tab, "#wall-view .wall-page")
        assert page_box["top"] >= people["bottom"] - 1


@pytest.mark.parametrize(("width", "height"), [(390, 844), (320, 568), (844, 390)])
async def test_bug_369_the_calendar_fits_a_phone(
    leaving: Scenario, fake_gcal: FakeGcal, width: int, height: int
) -> None:
    """Michael's phone, the calendar's Day view two days out: Today and the next day's arrow
    were cut off at the right edge, and its last button was cut short, under the tab bar."""
    page = await evening(leaving, fake_gcal)
    shown_ = {
        name: (await get(leaving, f"/wall/calendar?{at}")).text
        for name, at in (("day", "day=2026-10-24"), ("month", "month=2026-10"))
    }
    async with page_in_chrome(
        leaving, leaving.member("Erin"), "body", width=width, height=height
    ) as tab:
        await drawn(tab, page)
        for name, sheet in shown_.items():
            await tab.value(
                f"document.getElementById('wall-view').innerHTML = {json.dumps(sheet)}; true"
            )
            if out := os.environ.get("LOOK_OUT"):
                shot = await tab.call("Page.captureScreenshot", format="png")
                data = base64.b64decode(shot["result"]["data"])
                Path(out, f"{name}-{width}.png").write_bytes(data)
            page_ = await rect(tab, "#wall-view .wall-page")
            assert await tab.value(
                "(p => p.scrollWidth <= p.clientWidth)(document.querySelector('.wall-page'))"
            )
            past = await tab.value(
                "JSON.stringify([...document.querySelectorAll('.wall-page :is(.cal, .cal-bar,"
                " .cal-today, .sheet-nav, .sheet-arrow, .sheet-title, .page-home)')]"
                ".map(e => [e.className, e.getBoundingClientRect(), e.scrollWidth - e.clientWidth])"
                f".filter(([_, r, over]) => r.right > {page_['right']} || over > 1)"
                ".map(([name]) => name))"
            )
            assert json.loads(past) == []
            # at the end, its last button is whole and clear of the tabs
            await tab.value("(p => { p.scrollTop = p.scrollHeight; })"
                            "(document.querySelector('.wall-page')); true")  # fmt: skip
            tabs, home = await rect(tab, ".wall-tabs"), await rect(tab, ".page-home")
            if width < height:
                assert home["bottom"] <= tabs["top"]
            else:
                assert home["left"] >= tabs["right"]
            assert await tab.value(
                "(b => b.scrollHeight <= b.clientHeight + 1)(document.querySelector('.page-home'))"
            )
