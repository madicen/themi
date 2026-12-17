"""MP10 to MP12: the Modules pages in a real (headless) Chrome: nothing runs off the side of
a phone, and the search filters as you type. Skipped where Chrome isn't installed."""

from __future__ import annotations

from typing import Any

import pytest

from tests.integration.test_session_page_browser import CHROME, page_in_chrome, until
from tests.scenarios.harness import Scenario
from themi.web.auth import COOKIE_NAME, WebAuth

pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")

OFF_THE_SIDE = """[...document.querySelectorAll('main *')]
  .filter((e) => e.getBoundingClientRect().right > innerWidth + 1)
  .map((e) => e.tagName + '.' + e.className).slice(0, 5).join(' ')"""


async def test_the_pages_fit_a_phone_and_filter_as_you_type(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    async with page_in_chrome(scenario, erin, ready="body") as tab:
        origin = await tab.value("location.origin")
        session = WebAuth(scenario.app.store).start_session(erin)
        await tab.call("Network.setCookie", name=COOKIE_NAME, value=session, url=origin)
        await tab.call("Emulation.setDeviceMetricsOverride", width=390, height=844,
                       deviceScaleFactor=1, mobile=False)  # fmt: skip

        async def until_true(line: str) -> None:
            async def check() -> Any:
                return await tab.value(line)

            assert await until(check), line

        for path in (
            "/modules/browse",
            "/modules/group/cooking",
            "/modules/cooking",
            "/modules/travel",
            "/modules/group/home?to=off",
            "/modules",
        ):
            await tab.call("Page.navigate", url=f"{origin}{path}")
            await until_true(
                f"location.pathname + location.search === '{path}'"
                " && document.readyState === 'complete'"
            )
            assert await tab.value(OFF_THE_SIDE) == "", path

        # on Yours, where the last one left it
        find = "document.getElementById('module-find')"
        shown = "document.getElementById('{}').checkVisibility()"
        await tab.value(f"{find}.value = 'emoji'; {find}.dispatchEvent(new Event('input'))")
        await until_true("document.getElementById('group-cooking').hidden")
        # one that was under "Show 7 more"
        assert await tab.value(shown.format("module-item_emoji")) is True
        assert await tab.value(shown.format("module-tasks")) is False
        assert await tab.value(shown.format("module-more")) is True  # what Enter does
        await tab.value(f"{find}.value = ''; {find}.dispatchEvent(new Event('input'))")
        await until_true(shown.format("module-tasks"))
        assert await tab.value(shown.format("module-item_emoji")) is False  # folded again
