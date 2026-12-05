"""F80a (Michael's bug #322, 5 Dec: "the banner on the landscape view of the frame needs to be
fixed"): in landscape Themi's note sits on the Today card's heading line, and the timeline
starts under it, so the note never covers the track or its hour labels. Skipped without
Chrome."""

from __future__ import annotations

import json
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


async def test_the_note_never_covers_the_timeline_in_landscape(
    calendar: Scenario, fake_gcal: FakeGcal
) -> None:
    share(calendar)
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist")
    await calendar.run_periodic("calendar.busy")
    day = today(calendar)
    await task(calendar, "Erin", "Bring bins in", due=day - timedelta(days=1), chore=True)
    page = await screen(calendar)
    assert "wall-card wall-note" in page and "wall-today" in page
    async with page_in_chrome(
        calendar, calendar.member("Erin"), "body", width=1920, height=1080
    ) as tab:
        await drawn(tab, page)
        assert await tab.value("document.documentElement.dataset.shape") == "landscape"
        note = await box(tab, "#wall-note .wall-note")
        track = await box(tab, ".wall-today .tl")
        assert note["height"] > 0
        assert not overlaps(note, track)
        labels = json.loads(await tab.value(
            "JSON.stringify([...document.querySelectorAll('.wall-today .tl-tick')]"
            ".map(t => t.getBoundingClientRect()))"
        ))  # fmt: skip
        assert labels and not any(overlaps(note, t) for t in labels if t["width"] > 0)
