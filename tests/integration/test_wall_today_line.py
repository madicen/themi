"""F70g (Michael, 1 Dec: "remove the times in the boxes in the Today view so each calendar can
be one line instead of two"): a block in Today's timeline is its title alone, one line; its
time is in its label (and its sheet, on a tap). A row with events at the same time is a line
per lane. Wednesday 21 October 2026, Los Angeles."""

from __future__ import annotations

import re

from tests.fakes.gcal_api import FakeGcal
from tests.integration.test_wall_screen import calendar, screen, share
from tests.scenarios.harness import Scenario
from tests.scenarios.test_travel import local
from tests.scenarios.test_triage import ERIN

__all__ = ["calendar"]


def today_card(page: str) -> str:
    start = page.index('class="wall-card wall-today"')
    return page[start : page.index("</section>", start)]


async def test_a_block_is_its_title_and_says_its_time_in_its_label(
    calendar: Scenario, fake_gcal: FakeGcal
) -> None:
    share(calendar)
    fake_gcal.add_event(ERIN, local(15, 10), local(15, 25), summary="Pick up Allie")
    await calendar.run_periodic("calendar.busy")
    card = today_card(await screen(calendar))
    # the timeline's blocks; the phone's list (WL12) under it says the time in words
    line = re.sub(r'<ol class="wall-agenda">.*?</ol>', "", card, flags=re.S)
    assert "tl-when" not in line and "3:10" not in re.sub(r'aria-label="[^"]*"', "", line)
    # F77a: the home screen's track names whose it is in the label
    assert 'aria-label="Erin: Pick up Allie, 3:10\u20133:25 pm"' in card
    assert '<span class="tl-title">Pick up Allie</span>' in card
    assert 'class="tl-row" id="tl-track"' in card  # one lane: one line (F77a: the track)


async def test_a_row_with_events_at_once_is_a_line_per_lane(
    calendar: Scenario, fake_gcal: FakeGcal
) -> None:
    share(calendar)
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist")
    fake_gcal.add_event(ERIN, local(15, 30), local(16, 30), summary="Call")
    await calendar.run_periodic("calendar.busy")
    card = today_card(await screen(calendar))
    assert 'class="tl-row tl-lanes-2" id="tl-track"' in card  # F77a: the track's lanes
