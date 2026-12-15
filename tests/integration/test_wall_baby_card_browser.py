"""F88 (Michael): by day the baby card is as quiet as Together's other rows; at night it keeps
its border and its size, to be read across the room. Skipped without Chrome."""

from __future__ import annotations

import json
from collections.abc import Awaitable

import pytest

from tests.integration.test_session_page_browser import CHROME, Tab, page_in_chrome, until
from tests.integration.test_wall_columns_drag_browser import home
from tests.integration.test_wall_night import at
from tests.integration.test_wall_screen import screen, task, wall
from tests.integration.test_wall_top_browser import the_wall
from tests.scenarios.harness import Scenario
from tests.scenarios.test_baby import allie_as_a_baby, baby_logs
from themi import clock

__all__ = ["wall"]  # the fixture
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")


async def look(tab: Tab, selector: str) -> dict[str, str]:
    return json.loads(await tab.value(
        f"(function () {{ var s = getComputedStyle(document.querySelector({json.dumps(selector)}));"
        " return JSON.stringify({border: s.borderTopWidth, back: s.backgroundColor,"
        " size: s.fontSize, weight: s.fontWeight}); })()"
    ))  # fmt: skip


async def test_f88_the_day_card_looks_like_a_row_and_the_night_card_stands_out(
    wall: Scenario,
) -> None:
    allie = allie_as_a_baby(wall)
    baby_logs(wall).log(allie.id, "feed", {"amount": "4oz"}, by=wall.member("Erin"))
    await task(wall, "Erin", "Vet")
    page = await screen(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await the_wall(tab, page, "Wednesday, October 21")
        await tab.value(  # a row in the card's own column: each column has its colour
            "document.querySelector('.wall-baby').insertAdjacentElement('afterend',"
            " document.querySelector('.wall-entry').cloneNode(true)).id = 'row'; true"
        )
        row = await look(tab, "#row .wall-item")
        title = await look(tab, "#row .wall-title")
        card, state = await look(tab, ".wall-baby"), await look(tab, ".wall-baby-state")
        assert (card["border"], card["back"]) == ("0px", row["back"])
        assert (state["size"], state["weight"]) == (title["size"], title["weight"])
        height = await tab.value(
            "document.querySelector('.wall-baby-buttons button').getBoundingClientRect().height"
        )
        assert float(height) >= 44  # still easy to tap
        await tab.value("document.querySelector('.wall-baby').classList.add('wall-baby-night')")
        night, big = await look(tab, ".wall-baby"), await look(tab, ".wall-baby-state")
        assert night["border"] == "2px" and big["weight"] == "600"
        assert float(big["size"][:-2]) > 1.4 * float(state["size"][:-2])


async def test_f92_her_initial_can_be_read_at_night(wall: Scenario) -> None:
    allie = allie_as_a_baby(wall)
    at(wall, 23, 33)
    baby_logs(wall).log(allie.id, "feed", {"amount": "4oz"}, by=wall.member("Erin"))
    page = await screen(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await the_wall(tab, page, "Wednesday, October 21")
        await tab.value("document.body.classList.add('night'); true")
        ink = (
            "(function (s) { return getComputedStyle(document.querySelector('#wall-night ' + s))"
            ".color; })"
        )
        assert await tab.value(f"{ink}('.wall-avatar')") == await tab.value(
            f"{ink}('.wall-baby-state')"
        )


async def test_f91_how_much_outlasts_the_refresh_but_not_for_ever(wall: Scenario) -> None:
    allie = allie_as_a_baby(wall)
    baby_logs(wall).log(allie.id, "feed", {"amount": "4oz"}, by=wall.member("Erin"))
    await task(wall, "Erin", "Vet")  # `home` waits for a to-do
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await home(wall, tab)

        async def waits(part: str) -> bool:
            """Whether the part's own refresh is put off."""
            return await tab.value(
                "!document.dispatchEvent(new CustomEvent('htmx:beforeRequest', {cancelable: true,"
                f" detail: {{elt: document.getElementById({json.dumps(part)})}}}}))"
            )

        for part in ("wall-columns", "wall-night"):
            assert not await waits(part)
            await tab.value(
                f"var asks = document.getElementById({json.dumps(part)});"
                "asks.insertAdjacentHTML('beforeend', '<div data-hold-for=\"0.5\"></div>');"
                "asks.dispatchEvent(new CustomEvent('htmx:afterSwap', {bubbles: true})); true"
            )
            assert await waits(part)
            assert await until(lambda p=part: _not(waits(p)), 3)


async def _not(check: Awaitable[bool]) -> bool:
    return not await check
