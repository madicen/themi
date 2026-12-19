"""MV2 and MV3: Move to another calendar in a real headless Chrome, with the wall's own
stylesheet and shape script: on the portrait frame (1080 x 1920), the landscape frame
(1920 x 1080) and a phone, upright (390 x 844) and sideways (844 x 390). Every row is in the
card, none past the screen, and each is big enough to tap. Skipped without Chrome."""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fixtures.chrome import page_in_chrome
from tests.integration.test_session_page_browser import CHROME, Tab, until
from tests.integration.test_wall_landscape_browser import box
from tests.integration.test_wall_moves import (
    Frame,
    card_of,
    house,
    moving,
    on_a_phone,
    vals,
    wall_frame,
)
from tests.integration.test_wall_phone_browser import drawn
from tests.integration.test_wall_screen import calendar
from tests.integration.test_wall_shape_browser import size, wall_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_day_summary import local
from tests.scenarios.test_triage import ERIN
from themi import clock
from themi_google import keys

__all__ = ["calendar", "house", "wall_frame"]  # the fixtures
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")


async def picker(f: Frame, fake: FakeGcal, *, also: tuple[str, ...] = ()) -> tuple[str, str]:
    """The wall's page and the picker for Erin's cake pickup, as `f` (a frame or a phone)
    has them. `also`: more calendars of Erin's that Themi can write to."""
    more(f.s, fake, also)
    fake.add_event(ERIN, local(16, 30), local(17), summary="Pick up the cake")
    address = await card_of(f, "Pick up the cake")
    page = (await f.client.get("/wall")).text
    sheet = (await f.get(moving(address))).text
    clock.resume()
    return page, sheet


def more(s: Scenario, fake: FakeGcal, names: tuple[str, ...]) -> None:
    if not names:
        return
    reader = s.app.services.maybe(keys.calendars)
    assert reader is not None
    account = int(s.app.db.scalar(
        "SELECT id FROM linked_accounts WHERE member_id = ?", (s.member("Erin").id,)
    ))  # fmt: skip
    chosen = reader.calendars(account)
    added = [(fake.add_calendar(ERIN, name), name) for name in names]
    reader.choose(account, [*chosen, *added])


SIX = ("Work", "Soccer", "School")  # with Erin's own, the family's and Husband's: six


async def opened(tab: Tab, page: str, sheet: str) -> None:
    await wall_in(tab, page)
    await tab.value(f"document.getElementById('wall-view').innerHTML = {json.dumps(sheet)}; true")


async def rows(tab: Tab) -> list[dict[str, Any]]:
    found = await tab.value(
        "JSON.stringify([...document.querySelectorAll('.sheet-move')]"
        ".map(r => r.getBoundingClientRect()))"
    )
    return list(json.loads(found))


async def test_on_the_portrait_frame_every_row_is_in_the_card_one_to_a_line(
    wall_frame: Frame, fake_gcal: FakeGcal
) -> None:
    page, sheet = await picker(wall_frame, fake_gcal)
    s = wall_frame.s
    async with page_in_chrome(s, s.member("Erin"), "body", width=1080, height=1920) as tab:
        await opened(tab, page, sheet)
        card = await box(tab, ".wall-sheet")
        found = await rows(tab)
        assert len(found) == 3
        assert all(r["height"] >= 6.6 * 16 - 1 for r in found)  # a finger's width and more
        assert all(r["left"] >= card["left"] - 1 and r["right"] <= card["right"] + 1
                   for r in found)  # fmt: skip
        assert len({round(r["left"]) for r in found}) == 1  # one above the other
        assert card["top"] >= 0 and card["bottom"] <= 1920
        keep = await box(tab, ".sheet-back")
        assert keep["bottom"] <= 1920


# ----- MV3: landscape and the phone --------------------------------------------------------


async def test_on_the_landscape_frame_a_few_rows_are_one_to_a_line(
    wall_frame: Frame, fake_gcal: FakeGcal
) -> None:
    page, sheet = await picker(wall_frame, fake_gcal)
    s = wall_frame.s
    async with page_in_chrome(s, s.member("Erin"), "body", width=1920, height=1080) as tab:
        await opened(tab, page, sheet)
        assert await tab.value("document.documentElement.dataset.shape") == "landscape"
        found = await rows(tab)
        assert len(found) == 3 and len({round(r["left"]) for r in found}) == 1
        card = await box(tab, ".wall-sheet")
        assert card["top"] >= 0 and card["bottom"] <= 1080
        assert await tab.value("(s => s.scrollHeight <= s.clientHeight + 1)"
                               "(document.querySelector('.wall-sheet'))")  # fmt: skip


async def test_on_the_landscape_frame_six_calendars_go_two_to_a_line_and_fit(
    wall_frame: Frame, fake_gcal: FakeGcal
) -> None:
    page, sheet = await picker(wall_frame, fake_gcal, also=SIX)
    assert 'class="sheet-moves many"' in sheet
    s = wall_frame.s
    async with page_in_chrome(s, s.member("Erin"), "body", width=1920, height=1080) as tab:
        await opened(tab, page, sheet)
        found = await rows(tab)
        assert len(found) == 6
        assert len({round(r["left"]) for r in found}) == 2  # two to a line
        assert len({round(r["top"]) for r in found}) == 3
        assert all(r["height"] >= 64 for r in found)  # the frame's touch size
        card = await box(tab, ".wall-sheet")
        assert card["top"] >= 0 and card["bottom"] <= 1080
        assert await tab.value("(s => s.scrollHeight <= s.clientHeight + 1)"
                               "(document.querySelector('.wall-sheet'))")  # fmt: skip


async def test_the_repeating_question_and_moved_with_undo_fit_the_landscape_card(
    wall_frame: Frame, fake_gcal: FakeGcal
) -> None:
    fake_gcal.add_series(ERIN, local(17, 30), local(18, 15), "RRULE:FREQ=WEEKLY;COUNT=4",
                         summary="Swim lessons")  # fmt: skip
    address = await card_of(wall_frame, "Swim lessons")
    page = (await wall_frame.client.get("/wall")).text
    family = wall_frame.s.family_calendar  # type: ignore[attr-defined]
    which = (await wall_frame.get(moving(address, family))).text
    moved = (await wall_frame.post(moving(address), **vals(which, "Just this one"))).text
    clock.resume()
    s = wall_frame.s
    async with page_in_chrome(s, s.member("Erin"), "body", width=1920, height=1080) as tab:
        await opened(tab, page, which)
        assert len(await rows(tab)) == 2
        card = await box(tab, ".wall-sheet")
        assert card["bottom"] <= 1080
        await opened(tab, page, moved)
        undo = await box(tab, ".sheet-moved .sheet-button")
        card = await box(tab, ".wall-sheet")
        assert undo["height"] >= 64 and undo["right"] <= card["right"]


@pytest.mark.parametrize(("width", "height"), [(390, 844), (844, 390)])
async def test_on_a_phone_the_card_is_the_whole_screen_with_44px_rows(
    house: Scenario, fake_gcal: FakeGcal, width: int, height: int
) -> None:
    client, phone = await on_a_phone(house, "Erin")
    try:
        page, sheet = await picker(phone, fake_gcal, also=SIX)
    finally:
        await client.__aexit__(None, None, None)
    async with page_in_chrome(house, house.member("Erin"), "body", width=width,
                              height=height) as tab:  # fmt: skip
        await opened(tab, page, sheet)
        assert str(await tab.value("document.documentElement.dataset.shape")).startswith("phone")
        found = await rows(tab)
        assert len(found) == 6
        assert len({round(r["left"]) for r in found}) == 1  # one to a line, even sideways
        assert all(44 <= r["height"] < 64 for r in found)
        card = await box(tab, ".wall-sheet")
        assert card["right"] == pytest.approx(width, abs=1)  # the whole screen
        assert all(r["right"] <= card["right"] + 1 for r in found)
        assert await tab.value("(s => s.scrollWidth <= s.clientWidth + 1)"
                               "(document.querySelector('.wall-sheet'))")  # fmt: skip


async def test_turning_the_phone_keeps_the_picker_open(
    house: Scenario, fake_gcal: FakeGcal
) -> None:
    client, phone = await on_a_phone(house, "Erin")
    try:
        page, sheet = await picker(phone, fake_gcal)
    finally:
        await client.__aexit__(None, None, None)
    async with page_in_chrome(house, house.member("Erin"), "body", width=390,
                              height=844) as tab:  # fmt: skip
        await drawn(tab, page)  # htmx and every wall script, as the phone runs them
        await tab.value(
            f"document.getElementById('wall-view').innerHTML = {json.dumps(sheet)}; true"
        )
        await size(tab, 844, 390)
        assert await until(
            lambda: tab.value("document.documentElement.dataset.shape === 'phone-wide'")
        )
        assert len(await rows(tab)) == 3
        await size(tab, 390, 844)
        assert await until(lambda: tab.value("document.documentElement.dataset.shape === 'phone'"))
        assert len(await rows(tab)) == 3
