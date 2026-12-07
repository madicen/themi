"""F80a (Michael's bug #322, 5 Dec) and F82a (his bug #329, 5 Dec: "the alert bar is still
rendering over the top of the Today section on the landscape wall frame"): in landscape
Themi's note sits in the top bar, between the talk buttons and the weather, never in the Today
card. Rewritten for F82a, which moved it there (F80a had it on the Today heading's line).
Skipped without Chrome."""

from __future__ import annotations

from datetime import timedelta

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.integration.test_session_page_browser import CHROME, page_in_chrome
from tests.integration.test_wall_landscape_browser import box, drawn
from tests.integration.test_wall_screen import calendar, screen, share, task, today
from tests.scenarios.harness import Scenario
from tests.scenarios.test_travel import local
from tests.scenarios.test_triage import ERIN

__all__ = ["calendar"]
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")


def overlaps(a: dict[str, float], b: dict[str, float]) -> bool:
    return (
        a["left"] < b["right"] and b["left"] < a["right"]
        and a["top"] < b["bottom"] and b["top"] < a["bottom"]
    )  # fmt: skip


def inside(a: dict[str, float], b: dict[str, float]) -> bool:
    return (
        a["left"] >= b["left"] - 1 and a["right"] <= b["right"] + 1
        and a["top"] >= b["top"] - 1 and a["bottom"] <= b["bottom"] + 1
    )  # fmt: skip


async def landscape_with(calendar: Scenario, fake_gcal: FakeGcal, *, note: bool) -> str:
    share(calendar)
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist")
    await calendar.run_periodic("calendar.busy")
    if note:
        day = today(calendar)
        await task(calendar, "Erin", "Bring bins in", due=day - timedelta(days=1), chore=True)
    return await screen(calendar)


async def test_bug_329_the_note_is_in_the_top_bar_in_landscape(
    calendar: Scenario, fake_gcal: FakeGcal
) -> None:
    page = await landscape_with(calendar, fake_gcal, note=True)
    assert "wall-card wall-note" in page and "wall-today" in page
    async with page_in_chrome(
        calendar, calendar.member("Erin"), "body", width=1920, height=1080
    ) as tab:
        await drawn(tab, page)
        assert await tab.value("document.documentElement.dataset.shape") == "landscape"
        note = await box(tab, "#wall-note .wall-note")
        today_card = await box(tab, ".wall-today")
        clock_box = await box(tab, ".wall-when")
        asks = await box(tab, ".wall-asks")
        assert note["height"] > 0 and note["width"] > 0
        assert not overlaps(note, today_card)  # never in the Today card
        assert note["bottom"] <= today_card["top"]  # up in the top row
        assert note["left"] >= asks["right"] and note["left"] > clock_box["right"]
        if await tab.value("!!document.querySelector('.wall-weather')"):
            assert note["right"] <= (await box(tab, ".wall-weather"))["left"] + 1
        track = await box(tab, ".wall-today .tl")
        assert not overlaps(note, track)
        # the ✕ still puts it away
        assert await tab.value("!!document.querySelector('#wall-note .wall-note-x')")


async def test_f82a_the_today_heading_is_the_same_with_and_without_a_note(
    calendar: Scenario, fake_gcal: FakeGcal
) -> None:
    page = await landscape_with(calendar, fake_gcal, note=False)
    async with page_in_chrome(
        calendar, calendar.member("Erin"), "body", width=1920, height=1080
    ) as tab:
        await drawn(tab, page)
        bare = await box(tab, ".wall-today .wall-card-head")
        clock_box = await box(tab, ".wall-when")
    day = today(calendar)
    await task(calendar, "Erin", "Bring bins in", due=day - timedelta(days=1), chore=True)
    page = await screen(calendar)
    async with page_in_chrome(
        calendar, calendar.member("Erin"), "body", width=1920, height=1080
    ) as tab:
        await drawn(tab, page)
        with_note = await box(tab, ".wall-today .wall-card-head")
        assert abs(with_note["height"] - bare["height"]) < 1
        whole = await box(tab, ".wall-when")
        assert abs(whole["width"] - clock_box["width"]) < 1  # the clock never gives way
        assert (
            await tab.value(
                "getComputedStyle(document.querySelector('#wall-note .wall-note-text'))"
                ".textOverflow"
            )
            == "ellipsis"
        )
