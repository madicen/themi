"""F77c (Michael, 4 Dec: "after 4 columns for tasks we could move to two rows", then the
combined layout from the household mock-up): up to three people the wall's columns are one
row with Together among them. From four, the people sit alone in rows of up to four (5 is
3 + 2, 6 is 3 + 3), and Together is a strip under them, its first open items tickable, a
drop target for a held task. Landscape keeps one row, with compact heads from six people."""

from __future__ import annotations

import html
import json
import re
from datetime import timedelta

import pytest

from tests.fixtures.web import sign_in, web_client
from tests.integration.test_session_page_browser import CHROME, page_in_chrome
from tests.integration.test_wall_columns_drag_browser import SENT, glide, hold, home
from tests.integration.test_wall_landscape_browser import box, drawn
from tests.integration.test_wall_person_drag_browser import centre, mouse
from tests.integration.test_wall_screen import frame, screen, task, wall
from tests.integration.test_wall_taps import tap
from tests.scenarios.harness import Scenario
from themi import clock
from themi.accounts import SYSTEM, Role
from themi_home.wall_view import WallView, row_sizes

__all__ = ["wall"]  # the fixture
chrome = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")

MORE = ("Riley", "Jordan", "Casey", "Morgan", "Robin", "Lee")


def add(s: Scenario, count: int) -> None:
    """`count` more people after Erin and Husband."""
    for name in MORE[:count]:
        s.app.store.create_member(SYSTEM, name, Role.MEMBER)


def rows_on(page: str) -> list[list[str]]:
    rows = re.findall(r'<div class="wall-col-row">(.*?)\n</div>', page, re.S)
    return [re.findall(r'id="col-([a-z0-9]+)"', r) for r in rows]


def strip_of(page: str) -> str:
    start = page.index('class="wall-col wall-strip')
    return page[start : page.index("</section>", start)]


@pytest.mark.parametrize(
    ("count", "sizes"),
    [(1, [1]), (2, [2]), (3, [3]), (4, [4]), (5, [3, 2]), (6, [3, 3]), (7, [4, 3]), (8, [4, 4])],
)
def test_rows_of_up_to_four_the_first_the_fuller(count: int, sizes: list[int]) -> None:
    assert row_sizes(count) == sizes


async def test_three_people_are_one_row_with_together_among_them(wall: Scenario) -> None:
    add(wall, 1)
    page = await screen(wall)
    assert len(rows_on(page)) == 1 and "together" in rows_on(page)[0]
    assert len(rows_on(page)[0]) == 4 and "wall-strip" not in page


async def test_four_people_are_one_row_and_together_is_a_strip(wall: Scenario) -> None:
    add(wall, 2)
    page = await screen(wall)
    assert [len(r) for r in rows_on(page)] == [4]
    assert all("together" not in r for r in rows_on(page))
    assert 'data-to="family" id="col-together"' in strip_of(page)


async def test_five_and_six_people_are_two_rows_in_the_walls_order(wall: Scenario) -> None:
    add(wall, 3)
    view = WallView(wall.app.services)
    people = [f"m{m.id}" for m in view.people()]
    assert rows_on(await screen(wall)) == [people[:3], people[3:]]
    add_more = wall.app.store.create_member(SYSTEM, "Robin", Role.MEMBER)
    rows = rows_on(await screen(wall))
    assert [len(r) for r in rows] == [3, 3] and rows[1][-1] == f"m{add_more.id}"


async def test_the_strip_has_the_first_three_shared_and_how_many_more(wall: Scenario) -> None:
    add(wall, 2)
    for title in ("Bins", "Plumber", "Cake", "Gutters", "Rug"):
        await task(wall, "Erin", title, both="shared")
    strip = strip_of(await screen(wall))
    titles = re.findall(r'<span class="wall-title">([^<]+)</span>', strip)
    assert len(titles) == 3 and set(titles) < {"Bins", "Plumber", "Cake", "Gutters", "Rug"}
    assert ">+2</button>" in strip and 'hx-get="/wall/view/together"' in strip
    assert 'hx-post="/wall/tap"' in strip and "data-drag" not in strip
    assert 'data-spare="todos"' in strip  # a held task can be dropped on it


async def test_a_tap_on_the_strip_asks_who_did_it_across_it(wall: Scenario) -> None:
    add(wall, 2)
    yesterday = wall.today() - timedelta(days=1)
    bins = await task(wall, "Erin", "Bring bins in", due=yesterday, chore=True, both="either")
    async with web_client(wall) as client:
        await frame(wall, client)
        asked = await tap(wall, client, f"task-{bins.id}")
    strip = strip_of(asked.text)
    assert '<li class="wall-entry asking">' in strip and "Who did it?" in strip
    assert all(f">{name}</button>" in strip for name in ("Erin", "Husband", "Riley", "Jordan"))


async def test_wall_frames_says_together_is_a_strip(wall: Scenario) -> None:
    async with web_client(wall) as phone:
        await sign_in(wall, phone, "Erin")
        before = html.unescape((await phone.get("/wall/frames")).text)
        add(wall, 2)
        after = html.unescape((await phone.get("/wall/frames")).text)
    line = "With four or more people, Together is a strip under the columns."
    assert line not in before and line in after


@chrome
@pytest.mark.parametrize("count", [3, 4])  # five and six people
async def test_two_rows_fit_on_the_portrait_frame(wall: Scenario, count: int) -> None:
    add(wall, count)
    page = await screen(wall)
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await drawn(tab, page)
        cols = json.loads(
            await tab.value(
                "JSON.stringify([...document.querySelectorAll('.wall-col-row .wall-col')]"
                ".map(c => {"
                " const r = c.getBoundingClientRect(), n = c.querySelector('.wall-col-name')"
                ".getBoundingClientRect(), g = c.querySelector('.wall-col-go')"
                ".getBoundingClientRect();"
                " return [r.top, r.left, r.right, r.width, n.right, g.right]; }))"
            )
        )
        assert len({round(c[0]) for c in cols}) == 2  # two rows
        for _top, _left, right, width, name_right, go_right in cols:
            assert width >= (1080 - 80 - 3 * 20) / 4  # a quarter of the frame less the gaps
            assert name_right <= right and go_right <= right
        strip, week = await box(tab, ".wall-strip"), await box(tab, "#wall-week")
        last_row = max(c[0] for c in cols)
        assert last_row < strip["top"] < week["top"]


@chrome
async def test_landscape_six_people_one_row_compact_heads(wall: Scenario) -> None:
    add(wall, 4)
    page = await screen(wall)
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1920, height=1080) as tab:
        await drawn(tab, page)
        heads = json.loads(
            await tab.value(
                "JSON.stringify([...document.querySelectorAll('.wall-col-row .wall-col')]"
                ".map(c => {"
                " const r = c.getBoundingClientRect(), n = c.querySelector('.wall-col-name');"
                " return [r.top, n.scrollWidth <= n.clientWidth,"
                " getComputedStyle(c.querySelector('.wall-col-go')).display]; }))"
            )
        )
        assert len(heads) == 6 and len({round(h[0]) for h in heads}) == 1  # one row
        assert all(whole and go == "none" for _, whole, go in heads)
        strip, cols = await box(tab, ".wall-strip"), await box(tab, ".wall-col-rows")
        assert strip["top"] >= cols["bottom"]


@chrome
async def test_landscape_five_people_keep_the_full_heads(wall: Scenario) -> None:
    add(wall, 3)
    page = await screen(wall)
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1920, height=1080) as tab:
        await drawn(tab, page)
        shown = await tab.value(
            "getComputedStyle(document.querySelector('.wall-col .wall-col-go')).display"
        )
        assert shown != "none"


@chrome
async def test_a_held_task_dropped_on_the_strip_goes_to_together(wall: Scenario) -> None:
    add(wall, 2)
    vet = await task(wall, "Erin", "Vet")
    await task(wall, "Erin", "Bins", both="shared")
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await home(wall, tab)
        x, y = await centre(tab, f'#wall-columns [data-task="{vet.id}"]')
        tx, ty = await centre(tab, ".wall-strip .strip-items")
        await hold(tab, x, y)
        await glide(tab, x, y, tx, ty)
        outlined = await tab.value(
            "[...document.querySelectorAll('.wall-col.drop-over')].map(c => c.id).join()"
        )
        assert outlined == "col-together"
        await mouse(tab, "mouseReleased", tx, ty)
        (sent,) = json.loads(await tab.value(SENT))
        assert sent[3]["to"] == "family" and sent[3]["op"] == "move"
