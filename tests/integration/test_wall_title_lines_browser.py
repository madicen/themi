"""F71d (Michael's idea, 2 Dec: "Some tasks can have 5 or more lines of text with another line
for an overdue due date. Let's limit it to 2 lines (use ... at the end) and then 1 more line
for a due date"): a task's title on the wall is at most two lines, and its due line one, under
it. The words are all still in the page (only drawn shorter), so a screen reader reads them
whole. Headless Chrome at the frame's 1080 x 1920; skipped without Chrome."""

from __future__ import annotations

import json
import re
from datetime import timedelta

import pytest

from tests.integration.test_session_page_browser import CHROME, Tab, page_in_chrome
from tests.integration.test_wall_page_scroll_browser import open_page
from tests.integration.test_wall_screen import screen, task, wall
from tests.integration.test_wall_top_browser import the_wall
from tests.integration.test_wall_views import get
from tests.scenarios.harness import Scenario
from themi import clock

__all__ = ["wall"]  # the fixture
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")

LONG = (
    "Amazon Web Services past due notice for the October 2026 bill of 5.32 USD, which has to "
    "be paid before the account is suspended and every backup in it is deleted for good, so "
    "log in tonight"
)


async def lines(tab: Tab, row: str) -> dict[str, float]:
    return json.loads(await tab.value(
        "(function () {"
        f" var row = document.querySelector({json.dumps(row)});"
        " var t = row.querySelector('.wall-title'), s = row.querySelector('.wall-sub');"
        " var line = parseFloat(getComputedStyle(t).lineHeight);"
        " var r = {title: t.getBoundingClientRect().height / line,"
        "  cut: t.scrollHeight > t.clientHeight + 1};"
        " if (s) { r.sub = s.getBoundingClientRect().height"
        "  / parseFloat(getComputedStyle(s).lineHeight);"
        "  r.subBelow = s.getBoundingClientRect().top >= t.getBoundingClientRect().bottom - 1; }"
        " return JSON.stringify(r); })()"
    ))  # fmt: skip


async def long_and_short(s: Scenario) -> tuple[int, int]:
    overdue = s.today() - timedelta(days=12)
    long = await task(s, "Erin", LONG, due=overdue)
    short = await task(s, "Erin", "Vet")
    return long.id, short.id


async def test_a_long_title_in_a_column_is_two_lines_and_its_due_line_one(wall: Scenario) -> None:
    long, short = await long_and_short(wall)
    page = await screen(wall)
    assert LONG in page  # the words are all there
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await the_wall(tab, page, "Wednesday, October 21")
        got = await lines(tab, f'#wall-columns [data-task="{long}"]')
        assert round(got["title"]) == 2 and got["cut"], got
        assert round(got["sub"]) == 1 and got["subBelow"], got
        plain = await lines(tab, f'#wall-columns [data-task="{short}"]')
        assert round(plain["title"]) == 1 and not plain["cut"], plain


async def test_the_same_on_a_persons_page(wall: Scenario) -> None:
    long, short = await long_and_short(wall)
    path = f"/wall/view/person/{wall.member('Erin').id}"
    assert LONG in re.sub(r"\s+", " ", (await get(wall, path)).text)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await open_page(wall, tab, path)
        got = await lines(tab, f'#wall-view [data-task="{long}"]')
        assert round(got["title"]) == 2 and got["cut"], got
        assert round(got["sub"]) == 1, got
        plain = await lines(tab, f'#wall-view [data-task="{short}"]')
        assert round(plain["title"]) == 1, plain
