"""CK20: the parts of the cook screen that show now and then, in a real (headless) Chrome at
an iPad's size and a phone's: something the pantry may be out of, the ending's questions, her
recipe night with a step of hers and the look-ahead's oven buttons. Skipped without Chrome."""

from __future__ import annotations

from typing import Any

import pytest

from tests.integration.test_cook_screen_browser import LAYOUT, to_step_three
from tests.integration.test_session_page_browser import CHROME, page_in_chrome, until
from tests.scenarios.harness import Scenario
from themi import clock
from themi_home import cooking_screen, cooking_wrap, keys
from themi_home.cooking import Cooking, Session

pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")
SIZES = pytest.mark.parametrize(("width", "height"), [(1180, 820), (390, 844)])


async def cooking_now(scenario: Scenario) -> tuple[Cooking, Session]:
    clock.unfreeze()
    await to_step_three(scenario)
    cooking = scenario.app.services.maybe(keys.cooking)
    assert cooking is not None
    session = cooking.current(scenario.member("Erin"))
    assert session is not None
    return cooking, session


@SIZES
async def test_might_be_out_opens_under_its_line(
    scenario: Scenario, monkeypatch: pytest.MonkeyPatch, width: int, height: int
) -> None:
    cooking, session = await cooking_now(scenario)
    await cooking.advance(session, "stage:gather")
    monkeypatch.setattr(cooking_wrap, "might_be_out", lambda *_: {1, 2})
    async with page_in_chrome(
        scenario, scenario.member("Erin"), ".cook-moves", width=width, height=height
    ) as tab:
        assert await tab.value(LAYOUT) == ""
        outs = "[...document.querySelectorAll('.cook-out')]"
        assert await tab.value(f"{outs}.map(b => b.textContent).join()") == (
            "Might be out,Might be out"
        )
        opened = (
            "[...document.querySelectorAll('.cook-out-moves')].filter(d => d.offsetHeight).length"
        )
        assert await tab.value(opened) == 0
        await tab.value(f"{outs}[0].click(); {outs}[1].click(); true")
        assert await tab.value(opened) == 1
        assert await tab.value(LAYOUT) == ""
        await tab.value("window.themiCook.view().then(() => true)")
        assert await tab.value(opened) == 1  # drawn again: still open
        add = "document.querySelector('.cook-out-moves:not([hidden]) form:first-child button')"
        assert await tab.value(f"{add}.textContent") == "Add to groceries"
        await tab.value(f"{add}.click()")
        assert await until(lambda: tab.value("!document.querySelector('.cook-said').hidden"))
        assert await until(lambda: tab.value(f"{opened} === 0"))


@SIZES
async def test_the_ending_asks_in_the_main_area(
    scenario: Scenario, width: int, height: int
) -> None:
    cooking, session = await cooking_now(scenario)
    erin = scenario.member("Erin")
    recipe = cooking.recipes.get(session.recipe_id)
    assert recipe is not None and cooking.timers is not None
    cooking.timers.begin(erin, session, recipe, "2", 20, "Rice")
    await cooking.advance(session, "goto:3")
    async with page_in_chrome(scenario, erin, ".cook-moves", width=width, height=height) as tab:
        await tab.value("document.querySelector('form[data-move=finish] button').click()")
        answers = "[...document.querySelectorAll('.cook-answers button')].map(b => b.textContent)"
        assert await until(lambda: tab.value(f"{answers}.join() === 'Keep timers,Cancel them'"))
        assert await tab.value("document.querySelectorAll('.shell-moves button').length") == 0
        assert await tab.value("!document.querySelector('.cook-steps, [data-sheet-open=steps]')")
        assert await tab.value(LAYOUT) == ""
        await tab.value("document.querySelectorAll('.cook-answers button')[1].click()")
        assert await until(lambda: tab.value("!document.querySelector('.cook-timer')"))


@SIZES
async def test_her_night_her_step_and_the_tip(
    scenario: Scenario, monkeypatch: pytest.MonkeyPatch, width: int, height: int
) -> None:
    await cooking_now(scenario)
    drawn = cooking_screen.draw

    def draw(*args: Any) -> dict[str, Any]:
        out = drawn(*args)
        out["with_her"], out["last_time"] = "Allie", ["a bit salty"]
        out["step"]["kid"], out["step"]["note"] = "Allie", "It will be thin."
        heat = {"key": "preheat:2", "mode": 1, "temp": 350}
        out["strip"] = {
            "kind": "offer", "key": "preheat:2",
            "text": "Step 3 wants the oven at 350°F. Start it now?",
            "oven": [{**heat, "oven": o, "label": f"Preheat {o} oven"} for o in ("lower", "upper")],
            "at": "2026-10-21T16:00:00+00:00",
        }  # fmt: skip
        return out

    monkeypatch.setattr(cooking_screen, "draw", draw)
    async with page_in_chrome(
        scenario, scenario.member("Erin"), ".cook-moves", width=width, height=height
    ) as tab:
        assert await tab.value(LAYOUT) == ""
        whole = (
            "(s => { const e = document.querySelector(s); return e.scrollWidth <= e.clientWidth"
            " && e.textContent; })"
        )
        assert await tab.value(f"{whole}('.cook-her')") == "Allie's recipe night"
        assert (await tab.value(f"{whole}('.cook-kid .cook-headline')")).startswith("Allie: ")
        assert "salty" in await tab.value(f"{whole}('.cook-last-time')")
        tip = "[...document.querySelectorAll('.cook-strip button')].map(b => b.textContent).join()"
        assert await tab.value(tip) == "Preheat lower oven,Preheat upper oven,Done,Later"
        assert await tab.value("document.querySelectorAll('.cook-strip .primary').length") == 0
