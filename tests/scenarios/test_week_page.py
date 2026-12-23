"""WS5: the Week as a grid, days across and the parts of the day down, in Themi's words.
Nothing on it is a number or a colour ranked by energy; quiet and busy times are greyed, a
first guess is dashed, and a cell's answer goes by the same route as before."""

from __future__ import annotations

import re
from datetime import time

import httpx

from tests.fixtures.web import flash, sign_in
from tests.scenarios.harness import Scenario
from themi.accounts import SYSTEM, BusyTime
from themi.energy.week import WEEK_WORDS


def cell(page: str, cell_id: str) -> str:
    start = page.index(f'id="{cell_id}"')
    start = page.rindex("<", 0, start)
    end = min(i for i in (page.find("</details>", start), page.find("</div>", start)) if i > 0)
    return page[start:end]


async def test_days_across_and_the_parts_of_the_day_down(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/week")).text
    grid = page[page.index('<div class="week-grid">') : page.index('<p class="week-key')]
    days = re.findall(r'<h3 class="week-day-name"><span class="day-long">(\w+)</span>', grid)
    assert days == ["Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "Monday", "Tuesday"]
    assert len(re.findall(r'class="week-cell(?: guess| held)?"', grid)) == 21
    said = re.findall(r'<span class="week-words">([^<]+)</span>', grid)
    known = {w for _, w in WEEK_WORDS} | {
        "quiet hours", "busy (your busy times)", "busy on your calendar",
    }  # fmt: skip
    assert len(said) == 21 and set(said) <= known


async def test_no_score_and_no_ramp(scenario: Scenario, site: httpx.AsyncClient) -> None:
    """How a part goes is only ever words: every cell has the same look, whatever it says."""
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/week")).text
    grid = page[page.index('<div class="week-grid">') : page.index('<p class="week-key')]
    classes = set(re.findall(r'class="(week-cell(?: [^"]*)?)"', grid))
    assert classes <= {"week-cell", "week-cell guess", "week-cell held"}
    assert "style=" not in grid and "tone-" not in grid
    assert not re.search(r"\d+\s*(%|points|/\s*100)", page)
    css = (await site.get("/static/themi.css")).text
    assert not re.search(r"\.week-[\w-]*(low|steady|good|energy)", css)  # no class for a level


async def test_quiet_and_busy_greyed_without_answers(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    scenario.app.store.update_settings(
        SYSTEM, scenario.member("Erin").id,
        busy_times=[BusyTime((0, 1, 2, 3, 4), time(8), time(17))],
    )  # fmt: skip
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/week")).text
    morning = cell(page, "thursday-morning")
    assert 'class="week-cell held"' in morning and "busy (your busy times)" in morning
    assert "/week/correct" not in morning
    assert "/week/correct" in cell(page, "saturday-morning")


async def test_a_first_guess_is_dashed_until_answered(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get("/week")).text
    before = cell(page, "tuesday-evening")
    assert 'class="week-cell guess"' in before and "(a first guess)" in before
    words = re.search(r'<span class="week-words">([^<]+)</span>', before)
    assert words is not None
    response = await site.post(
        "/week/correct", data={"csrf": csrf, "weekday": "1", "part": "evening", "way": "right"}
    )
    assert response.headers["location"] == "/week#tuesday-evening"
    page = await flash(site, response.headers["location"])
    assert "Thanks. Tuesday evenings stay as they are." in page
    after = cell(page, "tuesday-evening")
    assert 'class="week-cell"' in after and "(a first guess)" not in after
    assert f'<span class="week-words">{words.group(1)}</span>' in after  # the same words


async def test_an_answer_changes_the_cell_and_leans_as_before(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    for _ in range(4):  # a few answers: enough to move it to other words
        await site.post(
            "/week/correct",
            data={"csrf": csrf, "weekday": "5", "part": "afternoon", "way": "better"},
        )
    page = await flash(site, "/week")
    assert "Saturday afternoons will lean a bit better from now on." in page
    assert "usually a good stretch" in cell(page, "saturday-afternoon")


async def test_every_cell_offers_the_three_answers_and_notices_links_to_settings(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/week")).text
    one = cell(page, "saturday-morning")
    for value, words in (
        ("better", "Usually better"),
        ("worse", "Usually harder"),
        ("right", "That&#39;s right"),
    ):
        assert f'name="way" value="{value}">{words}</button>' in one.replace("That's", "That&#39;s")
    assert 'href="/settings?open=tracking#tracking"' in page
