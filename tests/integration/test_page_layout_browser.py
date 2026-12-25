"""F111e (bugs #365 and #366, 23 Dec), in a real (headless) Chrome: Home's calendar key and the
recovery code ran down the page a letter at a time, as `.key` had two meanings; and opening ⋯ on
a list's item squeezed its name to one word a line. Skipped where Chrome isn't installed."""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests.fixtures.chrome import CHROME, Tab, page_in_chrome, until
from tests.scenarios.harness import Scenario
from themi.core import keys as core_keys
from themi.web import home_page
from themi.web.home_page import TodayRow

pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")

SIZES = [(390, 1000), (1280, 1000)]


async def go(tab: Tab, path: str, ready: str) -> None:
    await tab.value(f"location.href = {path!r}")
    assert await until(lambda: tab.value(
        f"document.readyState === 'complete' && !!document.querySelector({ready!r})"
    ))  # fmt: skip


async def boxes(tab: Tab, selector: str) -> list[dict[str, Any]]:
    """Each element's text and box; `lines`: how many its text runs over."""
    return json.loads(await tab.value(f"""JSON.stringify(
      [...document.querySelectorAll({selector!r})].map(e => {{
      const b = e.getBoundingClientRect(), r = document.createRange(); r.selectNodeContents(e);
      const text = document.createTreeWalker(e, NodeFilter.SHOW_TEXT), tops = new Set();
      while (text.nextNode()) {{ r.selectNodeContents(text.currentNode);
        for (const c of r.getClientRects()) if (c.width) tops.add(Math.round(c.top / 8)); }}
      return {{text: e.textContent.trim(), top: b.top, bottom: b.bottom, left: b.left,
               right: b.right, width: b.width, lines: tops.size}}; }}))"""))  # fmt: skip


@pytest.mark.parametrize(("width", "height"), SIZES)
async def test_homes_key_and_the_recovery_code_are_on_one_line(
    scenario: Scenario, monkeypatch: pytest.MonkeyPatch, width: int, height: int
) -> None:
    rows = [
        TodayRow("All day", "5 months", "family", "", True),
        TodayRow("3-4 pm", "Dentist", "p1", "", False),
    ]
    monkeypatch.setattr(
        home_page, "today_rows", lambda *_: (rows, [("Family", "family"), ("Erin", "p1")])
    )
    async with page_in_chrome(
        scenario, scenario.member("Erin"), "body", width=width, height=height
    ) as tab:
        await go(tab, "/", ".today-key")
        names = await boxes(tab, ".today-key > span")
        (card,) = await boxes(tab, ".card.today")
        (first, *_) = await boxes(tab, ".today-row")
        assert [n["text"] for n in names] == ["Family", "Erin"] and all(
            n["lines"] == 1 for n in names
        )
        for n in names:
            assert card["left"] < n["left"] and n["right"] < card["right"]
            assert n["bottom"] <= first["top"]

        # the code itself is made only once: its page's box, with a code's words in it
        await tab.value(
            "document.querySelector('main').innerHTML = "
            '\'<section class="card"><pre class="code-box">ABCD-EFGH-1234</pre></section>\''
        )
        (code,) = await boxes(tab, ".code-box")
        assert code["lines"] == 1 and code["width"] > 200


@pytest.mark.parametrize("page", ["recovery_code.html", "claim_key.html"])
def test_the_code_pages_use_that_box(page: str) -> None:
    from pathlib import Path

    import themi.web

    text = (Path(themi.web.__file__).parent / "templates" / page).read_text()
    assert '<pre class="code-box">' in text


@pytest.mark.parametrize(("width", "height"), SIZES)
async def test_an_opened_list_item_keeps_its_row(
    scenario: Scenario, width: int, height: int
) -> None:
    from themi.standard.lists import Lists

    erin = scenario.member("Erin")
    lists = scenario.app.services.get(Lists)
    made = lists.create(erin, "Things to Cook", personal=False)
    for item in ("Chicken seitan", "Cashew mac with the crumbs from last time and peas on top"):
        lists.add(made, [item], erin)
    async with page_in_chrome(scenario, erin, "body", width=width, height=height) as tab:
        await go(tab, f"/lists?open={made.id}", "ul.items details.more")
        row, dots = "ul.items button.tick", "ul.items details.more > summary"
        was, dots_was = await boxes(tab, row), await boxes(tab, dots)
        await tab.value(
            "document.querySelectorAll('ul.items details.more').forEach(d => d.open = true)"
        )
        now, dots_now = await boxes(tab, row), await boxes(tab, dots)
        panels = await boxes(tab, "ul.items .more-panel")
        assert len(now) == 2 and now[0]["lines"] == 1
        for before, after, d, e, panel in zip(was, now, dots_was, dots_now, panels, strict=True):
            assert (after["width"], after["left"]) == (before["width"], before["left"])
            assert (e["left"], e["top"] - after["top"]) == (d["left"], d["top"] - before["top"])
            assert e["left"] >= after["right"] and panel["top"] >= after["bottom"]


@pytest.mark.parametrize(("width", "height"), SIZES)
async def test_bug_370_a_ticked_task_stays_in_line_with_the_rest(
    scenario: Scenario, width: int, height: int
) -> None:
    """Michael, 24 Dec: a task ticked on Home sat against the card's edge, out of line."""
    erin = scenario.member("Erin")
    for title in ("Bring bins in", "Declutter the kitchen"):
        await scenario.app.services.get(core_keys.taskboard).create(
            erin, title, "physical", 1, nudge=False
        )
    async with page_in_chrome(scenario, erin, "body", width=width, height=height) as tab:
        await go(tab, "/", ".rows .row-item .row-title")
        was = await boxes(tab, ".rows .row-item .row-title")
        await tab.value("document.querySelector('.rows .round-tick').click(); true")
        assert await until(lambda: tab.value("!!document.querySelector('.row-done .row-title')"))
        (done,) = await boxes(tab, ".row-done .row-title")
        (row,) = await boxes(tab, ".row-done")
        assert done["left"] == was[0]["left"]
        assert done["top"] > row["top"] and row["bottom"] - row["top"] >= 56
