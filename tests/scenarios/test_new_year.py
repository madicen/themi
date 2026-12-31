"""NY1: "When does the ball drop?" on New Year's Eve, and on the days around it."""

from __future__ import annotations

from datetime import timedelta

import pytest
from pydantic import ValidationError

from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily
from tests.fixtures.new_year import chosen, eve, go, new_year, with_new_year
from tests.scenarios.harness import Scenario
from themi_home.new_year import NewYearHousehold, how_long

OTHER_DAYS = (
    "The ball drops on December 31, at 7 pm for the children, and again at midnight."
)  # fmt: skip


async def ask(s: Scenario) -> str:
    s.primary.queue_tool_call("when_ball_drops", {})
    s.primary.queue_text("Ages yet!")  # never sent: the words are Themi's own
    [said] = await s.say("Erin", "When does the ball drop?")
    return said


async def test_when_does_the_ball_drop(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with with_new_year(family, fake_telegram, wall=False) as s:
        go(eve(18, 18))
        assert await ask(s) == (
            "The children's ball drops at 7 pm, in 42 minutes. That's midnight in Rio de Janeiro. "
            "The ball drops again at midnight, in 5 hours and 42 minutes."
        )
        chosen(s, drops_at="19:15")
        assert "midnight in" not in await ask(s)
        chosen(s, drops_at="19:00", says_whose=False)
        assert "midnight in" not in new_year(s).told()
        chosen(s, midnight_drop=False)
        assert new_year(s).told() == "The children's ball drops at 7 pm, in 42 minutes."
        chosen(s, midnight_drop=True, early_drop=False)
        assert new_year(s).told() == "The ball drops at midnight, in 5 hours and 42 minutes."
        chosen(s, midnight_drop=False)
        assert "both are off" in new_year(s).told()


async def test_after_the_childrens_one(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with with_new_year(family, fake_telegram, wall=False) as s:
        go(eve(21))
        assert new_year(s).told() == (
            "The children's ball came down at 7 pm. The ball drops again at midnight, in 3 hours."
        )


async def test_the_days_around_it(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with with_new_year(family, fake_telegram, wall=False) as s:
        assert new_year(s).told() == OTHER_DAYS  # October
        go(eve(18, day=30))
        assert await ask(s) == OTHER_DAYS
        assert new_year(s).drops() == ()
        go(eve(10, day=1))
        assert new_year(s).told() == OTHER_DAYS
        assert len(new_year(s).drops()) == 2  # the night it still belongs to
        go(eve(10, day=2))
        assert new_year(s).drops() == ()
        chosen(s, early_drop=False)
        assert new_year(s).told() == "The ball drops on December 31, at midnight."


def test_the_settings() -> None:
    assert NewYearHousehold(drops_at="20:30").drops_at == "20:30"
    assert NewYearHousehold().said() == "The ball drops at 7 pm"
    assert NewYearHousehold(early_drop=False).said() == "The ball drops at midnight"
    for wrong in ({"drops_at": "late"}, {"falls_over": 3}):
        with pytest.raises(ValidationError):
            NewYearHousehold(**wrong)  # type: ignore[arg-type]


def test_how_long_counts_whole_minutes_and_at_least_one() -> None:
    assert how_long(timedelta(seconds=1)) == "1 minute"
    assert how_long(timedelta(minutes=42, seconds=18)) == "42 minutes"
    assert how_long(timedelta(hours=1, minutes=1)) == "1 hour and 1 minute"
