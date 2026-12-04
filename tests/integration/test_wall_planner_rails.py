"""F78c (from the household mock-up, 4 Dec: "Day view: frame, long stretches as rails"): with
four or more people the frame's day planner puts events of four hours or longer in a rail per
person, a slim column with their initial and the title written down it, and everything else in
one shared column, side by side only where events overlap. Up to three people it's unchanged.
Wednesday 21 October 2026, Los Angeles."""

from __future__ import annotations

import json
import re

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.integration.test_session_page_browser import CHROME, page_in_chrome, until
from tests.integration.test_wall_household_rows import add
from tests.integration.test_wall_screen import at, calendar, screen, share
from tests.integration.test_wall_top_browser import the_wall
from tests.integration.test_wall_views import get
from tests.scenarios.harness import Scenario
from tests.scenarios.test_day_summary import local
from tests.scenarios.test_triage import ERIN
from themi import clock
from themi_home.wall_view import WallEvent, lay_out_today

__all__ = ["calendar"]  # the fixture

SIX = [
    ("m1", "Erin", "p0"),
    ("m2", "Husband", "p1"),
    ("m3", "Riley", "p2"),
    ("m4", "Jordan", "p3"),
    ("m5", "Casey", "p4"),
    ("m6", "Morgan", "p5"),
    ("family", "Family", "family"),
]
TONE = {key: tone for key, _, tone in SIX}


def ev(row: str, title: str, start: tuple[int, int], end: tuple[int, int]) -> WallEvent:
    return WallEvent(row, TONE[row], title, at(*start), at(*end))


DAY = [  # the canvas's day
    ev("m1", "Work", (9, 0), (17, 0)),
    ev("m3", "School", (8, 15), (15, 0)),
    ev("m4", "School", (8, 15), (15, 0)),
    ev("m5", "Nursery", (9, 0), (13, 0)),
    ev("m2", "Shift", (12, 0), (18, 0)),
    ev("m3", "Piano", (16, 0), (16, 45)),
    ev("m6", "Swim", (17, 0), (18, 0)),
    ev("m4", "Football", (17, 30), (18, 30)),  # overlaps Swim
    ev("family", "Dinner", (18, 30), (19, 30)),  # touches Football: no overlap
    ev("m1", "Book club", (19, 30), (20, 30)),  # touches Dinner
]


def test_the_long_stretches_are_rails_in_the_walls_order() -> None:
    line = lay_out_today(at(7), SIX, DAY, [], live=False)
    assert line.rails is not None and line.shared is not None
    rails = [(r.name, r.initial, [b.title for b in r.blocks]) for r in line.rails]
    assert rails == [
        ("Erin", "E", ["Work"]),
        ("Husband", "H", ["Shift"]),
        ("Riley", "R", ["School"]),
        ("Jordan", "J", ["School"]),
        ("Casey", "C", ["Nursery"]),  # four hours exactly
    ]
    assert line.rails[0].blocks[0].label == "Erin: Work, 9 am\u20135 pm"


def test_the_rest_share_one_column_side_by_side_only_where_they_overlap() -> None:
    line = lay_out_today(at(7), SIX, DAY, [], live=False)
    assert line.shared is not None
    placed = {b.title: (b.col, b.cols) for b in line.shared}
    assert placed == {
        "Piano": (0, 1),
        "Swim": (0, 2),
        "Football": (1, 2),
        "Dinner": (0, 1),
        "Book club": (0, 1),
    }
    dinner = next(b for b in line.shared if b.title == "Dinner")
    assert (dinner.initial, dinner.tone, dinner.name) == ("", "family", "Family")
    assert next(b for b in line.shared if b.title == "Swim").initial == "M"


def test_the_rows_and_agenda_stay_for_the_phone() -> None:
    line = lay_out_today(at(7), SIX, DAY, [], live=False)
    assert len(line.rows) == 7 and len(line.agenda) == len(DAY)


def test_three_people_have_no_rails() -> None:
    line = lay_out_today(at(7), SIX[:3] + SIX[-1:], DAY[:1], [], live=False)
    assert line.rails is None and line.shared is None


async def big_day(calendar: Scenario, fake_gcal: FakeGcal) -> None:
    add(calendar, 2)
    share(calendar)
    fake_gcal.add_event(ERIN, local(9, day=23), local(17, day=23), summary="Work")
    fake_gcal.add_event(ERIN, local(18, day=23), local(19, day=23), summary="Tea")
    await calendar.run_periodic("calendar.busy")


async def test_the_sheet_has_rails_a_key_and_both_headings(
    calendar: Scenario, fake_gcal: FakeGcal
) -> None:
    await big_day(calendar, fake_gcal)
    text = (await get(calendar, "/wall/view/day/2026-10-23")).text
    assert 'class="pl pl-railed"' in text
    assert ">All day long</span>" in text and ">Everything else</span>" in text
    rail = re.search(
        r'<div class="pl-col pl-rail tone-p0"[^>]*aria-label="Erin, all day long"', text
    )
    assert rail is not None
    assert 'aria-label="Erin: Work, 9 am\u20135 pm"' in text
    assert (
        '<span class="pl-disc" aria-hidden="true">E</span><span class="pl-down">Work</span>' in text
    )
    key = text[text.index('<p class="pl-key">') :]
    key = key[: key.index("</p>")]
    names = re.findall(r"</span>([A-Z][a-z]+)</span>", key)
    assert names == ["Erin", "Husband", "Riley", "Jordan", "Family"]


async def test_two_people_keep_a_column_each(calendar: Scenario, fake_gcal: FakeGcal) -> None:
    share(calendar)
    fake_gcal.add_event(ERIN, local(9, day=23), local(17, day=23), summary="Work")
    await calendar.run_periodic("calendar.busy")
    text = (await get(calendar, "/wall/view/day/2026-10-23")).text
    assert "pl-railed" not in text and 'id="pl-family"' in text


@pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")
async def test_on_the_frame_the_shared_blocks_are_wide(
    calendar: Scenario, fake_gcal: FakeGcal
) -> None:
    add(calendar, 4)
    share(calendar)
    for start, end, title in ((9, 17, "Work"), (17, 18, "Swim"), (17, 18, "Call"), (19, 20, "Tea")):
        fake_gcal.add_event(ERIN, local(start, day=23), local(end, day=23), summary=title)
    await calendar.run_periodic("calendar.busy")
    page = await screen(calendar)
    sheet = (await get(calendar, "/wall/view/day/2026-10-23")).text
    script = re.search(r'<script src="([^"]*wall\.js[^"]*)"', page)
    assert script is not None
    clock.resume()
    member = calendar.member("Erin")
    async with page_in_chrome(calendar, member, "body", width=1080, height=1920) as tab:
        await the_wall(tab, page, "Friday, October 23")
        await tab.value(
            f"document.getElementById('wall-view').innerHTML = {json.dumps(sheet)};"
            f"var s = document.createElement('script'); s.src = {json.dumps(script.group(1))};"
            "s.onload = function () { document.getElementById('wall-view').dispatchEvent("
            "new CustomEvent('htmx:afterSwap', {bubbles: true})); };"
            "document.head.appendChild(s); true"
        )
        assert await until(
            lambda: tab.value("document.querySelector('.pl-shared .pl-block').style.top !== ''")
        )
        sizes = json.loads(
            await tab.value(
                "JSON.stringify({col: document.querySelector('.pl-shared')"
                ".getBoundingClientRect().width, rail: document.querySelector('.pl-rail')"
                ".getBoundingClientRect(), blocks: [...document.querySelectorAll("
                "'.pl-shared .pl-block')].map(b => b.getBoundingClientRect().width)})"
            )
        )
        assert len(sizes["blocks"]) == 3
        assert all(w >= sizes["col"] / 2 - 1 for w in sizes["blocks"])
        assert sizes["rail"]["width"] < 50 and sizes["rail"]["height"] > 0
        long = await tab.value("document.querySelector('.pl-long').getBoundingClientRect().height")
        assert long > 4 * 36  # eight hours: tall
