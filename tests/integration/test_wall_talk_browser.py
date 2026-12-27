"""F80c (Michael's bugs #326 and #327, 5 Dec): on the wall's Talk sheet, Send empties the box
at once and keeps the place in it, and the exchange opens at its newest line and follows each
new one, unless they've scrolled up to read. The sheet and the wall's own script in headless
Chrome; htmx's events are stood in for, as the other wall browser tests do. Skipped without
Chrome."""

from __future__ import annotations

import json
import re

import pytest

from tests.integration.test_session_page_browser import CHROME, Tab, page_in_chrome, until
from tests.integration.test_wall_list_views import get
from tests.integration.test_wall_screen import screen, wall
from tests.scenarios.harness import Scenario
from themi import clock
from themi_home.wall_talk import WallChat

__all__ = ["wall"]  # the fixture
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")

LOG = "document.querySelector('.talk-log')"
AT_FOOT = f"{LOG}.scrollHeight - {LOG}.scrollTop - {LOG}.clientHeight < 2"


async def sheet(s: Scenario, tab: Tab, picture: bytes = b"") -> None:
    """Husband's sheet with ten long lines today, wall.js listening, and the sheet's swap."""
    husband = s.member("Husband")
    chat = s.app.services.get(WallChat)
    chat.join(husband)
    for n in range(10):
        await chat.send_text(husband, f"Line {n}: " + "a few words more " * 8)
    if picture:
        await chat.send_photo(husband, picture, "Your day")
    page = await screen(s)
    script = re.search(r'<script src="([^"]*wall\.js[^"]*)"', page)
    css = re.search(r'<link rel="stylesheet" href="([^"]*wall\.css[^"]*)"', page)
    assert script is not None and css is not None
    found = (await get(s, f"/wall/talk?member={husband.id}")).text
    clock.resume()
    await tab.value(
        "document.body.innerHTML = '<div id=\"wall-view\"></div>';"
        "var l = document.createElement('link'); l.rel = 'stylesheet';"
        f"l.href = {json.dumps(css.group(1))};"
        "document.head.appendChild(l);"
        f"var s = document.createElement('script'); s.src = {json.dumps(script.group(1))};"
        "s.onload = function () { window.wallLoaded = true; };"
        "document.head.appendChild(s); true"
    )
    assert await until(lambda: tab.value("window.wallLoaded === true"))
    assert await until(
        lambda: tab.value("[...document.styleSheets].some(x => /wall\\.css/.test(x.href))")
    )
    await tab.value(
        f"var v = document.getElementById('wall-view'); v.innerHTML = {json.dumps(found)};"
        "v.dispatchEvent(new CustomEvent('htmx:afterSwap', {bubbles: true})); true"
    )


async def poll(tab: Tab, line: str) -> None:
    """The 3 s poll bringing one more line, as htmx swaps it into the log."""
    await tab.value(
        f"var log = {LOG};"
        "log.dispatchEvent(new CustomEvent('htmx:beforeSwap', {bubbles: true,"
        " detail: {target: log}}));"
        "var li = document.createElement('li'); li.className = 'talk-line';"
        f"li.textContent = {json.dumps(line)}; log.querySelector('ol').appendChild(li);"
        "log.dispatchEvent(new CustomEvent('htmx:afterSwap', {bubbles: true})); true"
    )


async def test_bug_326_the_exchange_keeps_to_its_newest_line(wall: Scenario) -> None:
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=900) as tab:
        await sheet(wall, tab)
        assert await tab.value(f"{LOG}.scrollHeight > {LOG}.clientHeight + 100")  # it scrolls
        assert await tab.value(AT_FOOT), "the sheet didn't open at the newest line"
        await poll(tab, "Themi's answer " + "and more " * 10)
        assert await tab.value(AT_FOOT), "a new line came in below the fold"
        # scrolled up to read: a poll leaves it there
        await tab.value(f"{LOG}.scrollTop = 0; true")
        await poll(tab, "Another line")
        assert await tab.value(f"{LOG}.scrollTop") == 0
        # back down: it follows again
        await tab.value(f"{LOG}.scrollTop = {LOG}.scrollHeight; true")
        await poll(tab, "And another " + "line " * 20)
        assert await tab.value(AT_FOOT)


async def test_bug_327_send_empties_the_box_and_keeps_its_place(wall: Scenario) -> None:
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=900) as tab:
        await sheet(wall, tab)
        await tab.value(
            "var box = document.getElementById('wall-talk'); box.value = 'add eggs'; box.focus();"
            "var form = document.querySelector('.talk-form');"
            "form.dispatchEvent(new CustomEvent('htmx:beforeRequest', {bubbles: true,"
            " detail: {elt: form}})); true"
        )
        assert await tab.value("document.getElementById('wall-talk').value") == ""
        # the sheet comes back (a new box): the place is kept in it
        sheet_html = await tab.value("document.getElementById('wall-view').innerHTML")
        await tab.value(
            "var v = document.getElementById('wall-view');"
            f"document.activeElement.blur(); v.innerHTML = {json.dumps(sheet_html)};"
            "v.dispatchEvent(new CustomEvent('htmx:afterSwap', {bubbles: true})); true"
        )
        assert await tab.value("document.activeElement.id") == "wall-talk"
        assert await tab.value("document.getElementById('wall-talk').value") == ""
        assert await tab.value(AT_FOOT)


async def test_bug_333_a_spoken_lines_answer_opens_at_the_newest_line(wall: Scenario) -> None:
    """F82b: the mic's answer comes through wall.js's own fetch, not htmx: the new sheet
    opened at the top, and every poll after took that for "scrolled up to read"."""
    from tests.integration.test_wall_mic_browser import STAND_INS

    husband = wall.member("Husband")
    async with page_in_chrome(
        wall, wall.member("Erin"), "body", width=1080, height=900, before=STAND_INS
    ) as tab:
        await sheet(wall, tab)
        answer = (await get(wall, f"/wall/talk?member={husband.id}")).text
        mic = "document.querySelector('[data-talk-mic]')"
        assert await until(lambda: tab.value(f"!!{mic} && !{mic}.hidden"))
        await tab.value(f"{LOG}.scrollTop = 0; {mic}.click(); true")  # listening
        assert await until(lambda: tab.value(f"{mic}.classList.contains('on')"))
        await tab.value(f"{mic}.click(); true")  # Send
        assert await until(lambda: tab.value("window.__said.length === 1"))
        await tab.value(
            "window.__answer({ ok: true, text: function () {"
            f" return Promise.resolve({json.dumps(answer)}); }} }}); true"
        )
        assert await until(lambda: tab.value(f"!!{LOG} && {LOG}.scrollHeight > 0"))
        assert await until(lambda: tab.value(AT_FOOT)), "the spoken answer opened at the top"
        await poll(tab, "Themi's next line " + "and more " * 10)
        assert await tab.value(AT_FOOT), "the next poll didn't follow"


async def test_a_line_is_replied_to_and_a_picture_opens(wall: Scenario) -> None:
    """CH6: Reply says which line is meant, and the poll waits while a picture is open."""
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=900) as tab:
        await sheet(wall, tab, b"\x89PNG\r\n\x1a\n" + b"0" * 40)
        held = "document.querySelector('.talk-form input[name=reply_to]')"
        replying = "document.querySelector('[data-talk-replying]')"
        await tab.value("document.querySelector('[data-talk-reply]').click(); true")
        assert await tab.value(f"{held}.value !== '' && !{replying}.hidden")
        assert await tab.value(f"{replying}.textContent.includes('Replying to')")
        await tab.value("document.querySelector('[data-talk-noreply]').click(); true")
        assert await tab.value(f"{held}.value === '' && {replying}.hidden")

        picture = "document.querySelector('[data-talk-picture]')"
        waits = (
            f"(() => {{ var e = new CustomEvent('htmx:beforeSwap', {{bubbles: true,"
            f" detail: {{target: {LOG}, shouldSwap: true}}}}); {LOG}.dispatchEvent(e);"
            " return e.detail.shouldSwap; })()"
        )
        assert await tab.value(waits) is True
        await tab.value(f"{picture}.click(); true")
        assert await tab.value(f"{picture}.classList.contains('full')")
        assert await tab.value(waits) is False
        await tab.value(f"{picture}.click(); true")
        assert await tab.value(waits) is True
