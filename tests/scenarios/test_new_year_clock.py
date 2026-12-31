"""NY5: the wall's clock is hidden from an hour before the children's drop until its bedtime, and
nothing else on a frame says what time it is."""

from __future__ import annotations

import re
from datetime import datetime

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily
from tests.fixtures.new_year import PACIFIC, chosen, eve, go, new_year, page, read, with_new_year
from tests.fixtures.web import sign_in, web_client
from tests.scenarios.harness import Scenario
from themi_home.wall_view import WallEvent, WallView, lay_out_today

TOP = "/wall/part/top"


def when(html: str) -> tuple[str, str]:
    """What's where the clock is, and the line above it."""
    small = re.search(r'<p class="wall-date">(.*?)</p>', html)
    big = re.search(r'<p class="wall-time[^"]*">(.*?)</p>', html, re.S)
    assert small and big
    return " ".join(read(big[1]).split()), small[1]


async def clock_is(s: Scenario, moment: datetime) -> str:
    go(moment)
    return when(await page(s, TOP))[0]


async def test_the_evening(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with with_new_year(family, fake_telegram) as s:
        go(eve(17, 59))
        top = await page(s, TOP)
        assert when(top) == ("5:59 PM", "Thursday, December 31")
        assert 'data-at="5:59 PM"' in top
        go(eve(18, 1))
        for path in (TOP, "/wall"):
            shown = await page(s, path)
            assert when(shown) == ("Thursday", "December 31")
            assert 'data-at="a while ago"' in shown  # "Updated a while ago"
            assert "6:01" not in shown and "PM" not in read(shown)
        for moment in (eve(18, 59, 30), eve(19), eve(19, 1), eve(21), eve(22, 59)):
            assert await clock_is(s, moment) == "Thursday"
        assert await clock_is(s, eve(23)) == "11:00 PM"  # the wall's bedtime
        assert "11:00" in await page(s, "/wall/part/night")
        assert await clock_is(s, eve(9, day=1)) == "9:00 AM"


async def test_a_grown_ups_own_phone_says_the_time(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_new_year(family, fake_telegram) as s:
        go(eve(18, 30))
        async with web_client(s) as client:
            await sign_in(s, client, "Erin")
            for path in ("/wall", TOP):
                assert when((await client.get(path)).text)[0] == "6:30 PM"


async def test_when_it_isnt_hidden(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with with_new_year(family, fake_telegram) as s:
        assert await clock_is(s, eve(18, 30, day=30)) == "6:30 PM"
        go(eve(18, 30))
        for name in ("early_drop", "hide_clock"):
            chosen(s, **{name: False})
            assert when(await page(s, TOP))[0] == "6:30 PM"
            chosen(s, **{name: True})
        assert when(await page(s, TOP))[0] == "Thursday"
        new_year(s).side.change("call_off", s.member("Erin"))
        assert when(await page(s, TOP))[0] == "6:30 PM"


async def test_a_hold_or_no_answer_doesnt_bring_it_back(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_new_year(family, fake_telegram, wait_for_word=True) as s:
        go(eve(18, 10))
        new_year(s).side.change("hold", s.member("Erin"), minutes=90)
        assert await clock_is(s, eve(18, 11)) == "Thursday"
        assert await clock_is(s, eve(22)) == "Thursday"  # let go at 9:29, and still hidden
        assert new_year(s).side.drop() is not None


@pytest.mark.parametrize(
    ("bedtime", "hidden", "back"),
    [("18:30", eve(18, 29), eve(18, 31)), ("00:30", eve(0, 29, day=1), eve(0, 31, day=1))],
)
async def test_the_walls_bedtime_ends_it(
    family: SeededFamily, fake_telegram: FakeTelegram, bedtime: str, hidden: datetime,
    back: datetime,
) -> None:  # fmt: skip
    async with with_new_year(family, fake_telegram) as s:
        s.app.store.set_household_value("wall", "bedtime", bedtime)
        assert ":" not in await clock_is(s, hidden)
        assert ":" in await clock_is(s, back)


def party(title: str, *hours: int) -> WallEvent:
    start, end = (datetime(2026, 12, 31, h, tzinfo=PACIFIC) for h in hours)
    return WallEvent("family", "family", title, start, end)


async def test_the_day_has_no_now(
    family: SeededFamily, fake_telegram: FakeTelegram, monkeypatch: pytest.MonkeyPatch
) -> None:
    day = [party("Skating", 10, 12), party("Dinner", 17, 19)]
    monkeypatch.setattr(WallView, "has_calendar", lambda self: True)
    monkeypatch.setattr(WallView, "events", lambda self, d, *_: day if d.day == 31 else [])
    async with with_new_year(family, fake_telegram) as s:
        go(eve(17, 30))
        shown = await page(s, "/wall/part/today")
        assert "tl-now" in shown and "tl-past" in shown and "agenda-now" in shown
        go(eve(18, 30))
        for path in ("/wall/part/today", "/wall/view/day/2026-12-31"):
            shown = await page(s, path)
            for mark in ("tl-now", "tl-past", "pl-now", "pl-past", "agenda-now", " past"):
                assert mark not in shown, (path, mark)
            assert "Skating" in shown and "Dinner" in shown  # the whole day, over or not
            assert "18:" not in shown
        # what keeps its time
        assert "5\u20137 pm" in await page(s, "/wall/view/day/2026-12-31")


def test_the_line_is_laid_from_the_days_start() -> None:
    line = lay_out_today(eve(0), [("family", "Family", "family")], [party("Dinner", 17, 19)], [],
                         marks=False)  # fmt: skip
    assert not line.live and line.track is not None
    assert line.track.start == eve(8)


async def test_the_answer_says_so(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with with_new_year(family, fake_telegram) as s:
        go(eve(15))
        said = new_year(s).side.would_say("set", at="19:00")
        assert said.endswith("That's midnight in Rio de Janeiro. The wall's clock hides from 6 pm.")
        chosen(s, hide_clock=False)
        assert "clock" not in new_year(s).side.would_say("set", at="19:00")
