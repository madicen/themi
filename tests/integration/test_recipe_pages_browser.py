"""RC9 to RC11: the Recipes pages in a real (headless) Chrome: nothing runs off the side of a
phone. Skipped where Chrome isn't installed."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest

from tests.fixtures.cookbook import load
from tests.integration.test_modules_page_browser import OFF_THE_SIDE
from tests.integration.test_session_page_browser import CHROME, Tab, page_in_chrome, until
from tests.scenarios.harness import Scenario
from tests.unit.test_cooking_note_sort import answer
from themi.web.auth import COOKIE_NAME, WebAuth

pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")


class Site:
    """The website in a tab, signed in as Erin."""

    def __init__(self, tab: Tab, origin: str) -> None:
        self.tab = tab
        self.origin = origin

    async def size(self, width: int, height: int) -> None:
        await self.tab.call("Emulation.setDeviceMetricsOverride", width=width, height=height,
                            deviceScaleFactor=1, mobile=False)  # fmt: skip

    async def true(self, line: str) -> None:
        async def check() -> Any:
            return await self.tab.value(line)

        assert await until(check), line

    async def go(self, path: str) -> None:
        await self.tab.value("window.leaving = true")
        await self.tab.call("Page.navigate", url=self.origin + path)
        await self.true("!window.leaving && document.readyState === 'complete'")


@asynccontextmanager
async def in_chrome(scenario: Scenario) -> AsyncIterator[Site]:
    erin = scenario.member("Erin")
    async with page_in_chrome(scenario, erin, ready="body") as tab:
        site = Site(tab, await tab.value("location.origin"))
        session = WebAuth(scenario.app.store).start_session(erin)
        await tab.call("Network.setCookie", name=COOKIE_NAME, value=session, url=site.origin)
        yield site


async def test_the_book_pages_fit_a_phone(scenario: Scenario) -> None:
    load(scenario.app.services)
    async with in_chrome(scenario) as site:
        await site.size(390, 844)
        book = "/recipes/book/cookbook"
        for path in ("/recipes", "/recipes?q=sauce", book, f"{book}?q=sauce"):
            await site.go(path)
            assert await site.tab.value(OFF_THE_SIDE) == "", path
        await site.go(f"{book}?section=Desserts")
        assert await site.tab.value("document.documentElement.scrollWidth <= innerWidth")
        row = "document.querySelector('.one-row')"  # it scrolls by itself, on one line
        assert await site.tab.value(f"{row}.offsetHeight") < 60


async def test_a_recipe_on_a_phone_and_wide(scenario: Scenario) -> None:
    """RC10: on a phone, Cook this is over the menu bar wherever the page is scrolled to;
    with room, the ingredients are beside the steps."""
    load(scenario.app.services)
    names = ("Pancakes", "Roasted Vegetables", "Weights of Common Ingredients")
    ids = [scenario.app.db.scalar("SELECT id FROM recipes WHERE name = ?", (n,)) for n in names]
    top = "document.querySelector('{}').getBoundingClientRect().{}"
    async with in_chrome(scenario) as site:
        await site.size(390, 844)
        for n in ids:
            await site.go(f"/recipes/{n}?scale=double")
            assert await site.tab.value("document.documentElement.scrollWidth <= innerWidth")
        await site.go(f"/recipes/{ids[0]}")
        bar = await site.tab.value(top.format(".tabs", "top"))
        assert abs(await site.tab.value(top.format(".recipe-moves", "bottom")) - bar) <= 1
        await site.tab.value("window.scrollTo(0, document.body.scrollHeight)")
        moves = await site.tab.value(top.format(".recipe-moves", "top"))
        assert await site.tab.value(top.format(".recipe-steps", "bottom")) <= moves
        await site.size(1200, 800)
        assert await site.tab.value(
            f"{top.format('.recipe-uses', 'right')} <= {top.format('.recipe-steps', 'left')}"
        )


async def test_the_note_opens_under_its_step(scenario: Scenario) -> None:
    """RC11: one at a time, right under the step, on a phone; and its words are saved there."""
    load(scenario.app.services)
    pancakes = scenario.app.db.scalar("SELECT id FROM recipes WHERE name = 'Pancakes'")
    async with in_chrome(scenario) as site:
        await site.size(390, 844)
        await site.go(f"/recipes/{pancakes}?scale=double")
        pencil = "document.querySelector('#{} .pencil')"
        panel = "document.querySelector('#{} .note-panel').checkVisibility()"
        await site.tab.value(pencil.format("line-1") + ".click()")
        await site.true(panel.format("line-1"))
        await site.tab.value(pencil.format("step-2") + ".click()")
        await site.true(f"{panel.format('step-2')} && !{panel.format('line-1')}")
        assert await site.tab.value("document.documentElement.scrollWidth <= innerWidth")
        assert await site.tab.value(OFF_THE_SIDE) == ""
        scenario.primary.queue_structured(answer("note", note="sift it"))
        await site.tab.value(
            "document.querySelector('#step-2 [name=said]').value = 'sift it';"
            "document.querySelector('#step-2 .note-words button').click()"
        )
        await site.true("location.hash === '#step-2' && !!document.querySelector('.cook-note')")
        assert await site.tab.value("location.search") == "?scale=double"
        seen = "document.querySelector('{}').getBoundingClientRect()"
        assert await site.tab.value(  # what happened is said, and doesn't cover the step
            f"{seen.format('.flash')}.bottom <= {seen.format('#step-2')}.top"
        )
