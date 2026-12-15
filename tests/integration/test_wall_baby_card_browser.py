"""F88 (Michael): by day the baby card is as quiet as Together's other rows; at night it keeps
its border and its size, to be read across the room. Skipped without Chrome."""

from __future__ import annotations

import json

import pytest

from tests.integration.test_session_page_browser import CHROME, Tab, page_in_chrome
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
