"""ST1: the Settings page's script in a real (headless) Chrome: finding a setting, a link to
a row opening it, and a save coming back to the row. Skipped where Chrome isn't installed."""

from __future__ import annotations

from typing import Any

import pytest

from tests.integration.test_session_page_browser import CHROME, page_in_chrome, until
from tests.scenarios.harness import Scenario
from themi.standard.breaks import BreaksPreferences
from themi.web.auth import COOKIE_NAME, WebAuth

pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")


async def test_the_settings_page_finds_opens_and_comes_back(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    async with page_in_chrome(scenario, erin, ready="body") as tab:
        origin = await tab.value("location.origin")
        session = WebAuth(scenario.app.store).start_session(erin)
        await tab.call("Network.setCookie", name=COOKIE_NAME, value=session, url=origin)

        async def until_true(line: str) -> None:
            async def check() -> Any:
                return await tab.value(line)

            assert await until(check), line

        opened = "document.querySelector('#breaks details')?.open"
        await tab.call("Page.navigate", url=f"{origin}/settings#breaks")
        await until_true(f"{opened} === true")

        find = "document.getElementById('settings-find')"
        await tab.value(f"{find}.value = 'sprint'; {find}.dispatchEvent(new Event('input'))")
        await until_true("document.getElementById('breaks').hidden")
        assert await tab.value("document.getElementById('body-double').hidden") is False
        assert await tab.value("document.getElementById('settings-none').hidden") is True
        await tab.value(f"{find}.value = ''; {find}.dispatchEvent(new Event('input'))")

        await tab.call("Page.navigate", url=f"{origin}/settings?open=breaks")  # no #: not a link
        await until_true(f"location.search === '?open=breaks' && {opened} === true")
        await until_true(f"{find}.parentElement.hidden === false")  # its script has run
        await tab.value(
            "var i = document.getElementById('input-break_extend_minutes'); i.value = 25;"
            "i.dispatchEvent(new Event('input', {bubbles: true}))"
        )
        await until_true("document.getElementById('save-said').textContent.includes('not saved')")
        await tab.value("document.querySelector('.savebar button').click()")
        await until_true("location.search === '' && document.body.innerText.includes('Saved.')")
        await until_true(f"{opened} === true")  # the row they were on, though the link isn't
    saved = scenario.app.store.preferences(erin.id, BreaksPreferences)
    assert saved.break_extend_minutes == 25


async def test_more_finds_a_page(scenario: Scenario) -> None:
    """ST3: the same script on the More page: only what matches is drawn, and its heading."""
    erin = scenario.member("Erin")
    async with page_in_chrome(scenario, erin, ready="body") as tab:
        origin = await tab.value("location.origin")
        session = WebAuth(scenario.app.store).start_session(erin)
        await tab.call("Network.setCookie", name=COOKIE_NAME, value=session, url=origin)
        await tab.call("Page.navigate", url=f"{origin}/more")
        find = "document.getElementById('page-find')"

        async def ready() -> Any:
            return await tab.value(f"{find}?.parentElement.hidden === false")

        assert await until(ready)
        drawn = (
            "[...document.querySelectorAll('.menu-entry, [data-group] h2')]"
            ".filter(e => e.offsetParent).map(e => e.innerText.split('\\n')[0]).join('|')"
        )
        search = f"{find}.value = '%s'; {find}.dispatchEvent(new Event('input'))"
        await tab.value(search % "cookbook")
        assert await tab.value(drawn) == "Kitchen|Recipes"
        await tab.value(search % "nothing like it")
        assert await tab.value(drawn) == ""
        assert await tab.value("document.getElementById('page-none').hidden") is False
        await tab.value(search % "")
        assert "Home and family|" in await tab.value(drawn)
