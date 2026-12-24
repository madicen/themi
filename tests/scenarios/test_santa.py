"""SN1: "Where's Santa?" on Christmas Eve, and on the days around it."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.travel import FakeTravel
from tests.fixtures.family import SeededFamily
from tests.fixtures.santa import eve, go, with_santa
from tests.scenarios.harness import Scenario
from themi_home import keys
from themi_home.santa import OTHER_DAYS, SantaHousehold


async def ask(s: Scenario) -> str:
    s.primary.queue_tool_call("where_is_santa", {})
    s.primary.queue_text("He's over Timbuktu!")  # never sent: the words are Themi's own
    [said] = await s.say("Erin", "Where's Santa?")
    return said


async def test_wheres_santa_on_christmas_eve(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_travel: FakeTravel
) -> None:
    async with with_santa(family, fake_telegram, fake_travel) as s:
        go(eve(18, 5))
        assert await ask(s) == (
            "Santa's in Nuuk, about 3,350 miles from us. Next is St. John's, around 7:30 pm. "
            "He reaches our house around 11:45 pm."
        )


async def test_the_days_around_it_say_when_he_sets_off(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_travel: FakeTravel
) -> None:
    async with with_santa(family, fake_telegram, fake_travel) as s:
        santa = s.app.services.get(keys.santa)
        assert await ask(s) == OTHER_DAYS  # October
        go(eve(18, day=23))
        assert santa.told() == OTHER_DAYS
        go(eve(0, 20))
        assert santa.told().startswith("Santa's at the North Pole. He sets off around 1 am")
        go(eve(23, 20))
        assert santa.told().endswith("He reaches our house around 11:45 pm.")
        go(eve(9, day=25))
        assert "circling Denver" in santa.told()  # nobody has sent him on
        s.app.store.set_household_value("santa", "wait_for_word", False)
        assert "back at the North Pole" in santa.told()
        go(eve(9, day=26))
        assert santa.told() == OTHER_DAYS


async def test_with_no_travel_there_is_no_distance(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_santa(family, fake_telegram, wall=False) as s:
        go(eve(18, 5))
        assert "miles" not in s.app.services.get(keys.santa).told()


async def test_he_comes_between_8_pm_and_2_am(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_santa(family, fake_telegram) as s:
        store = s.app.services.store
        for fine in ("20:00", "00:30", "02:00"):
            store.set_household_value("santa", "arrival", fine)
            assert store.household(SantaHousehold).arrival == fine
    with pytest.raises(ValidationError):
        SantaHousehold(arrival="15:00")
    with pytest.raises(ValidationError):
        SantaHousehold(arrival="late")
