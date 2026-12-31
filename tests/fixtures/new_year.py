"""The family with the wall and New Year on, on New Year's Eve (NY prompts)."""

from __future__ import annotations

import html
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import connector_options, family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import web_client
from tests.integration.test_wall_screen import frame, words
from tests.scenarios.harness import Scenario
from themi import clock
from themi.modules import Module
from themi_home import keys
from themi_home.new_year import NewYear, NewYearModule
from themi_home.wall import WallModule

PACIFIC = ZoneInfo("America/Los_Angeles")


def eve(hour: int, minute: int = 0, second: int = 0, *, day: int = 31) -> datetime:
    """That time on December 31, 2026; `day=1` is January 1."""
    year, month = (2027, 1) if day < 5 else (2026, 12)
    return datetime(year, month, day, hour, minute, second, tzinfo=PACIFIC)


def go(moment: datetime) -> None:
    clock.advance(moment - clock.now())


@asynccontextmanager
async def with_new_year(
    family: SeededFamily, telegram: FakeTelegram, *, wall: bool = True, **settings: Any
) -> AsyncIterator[Scenario]:
    """Started, with those household settings of the module's."""
    options = connector_options(timezone=family.family.timezone)
    more: list[Module] = [WallModule()] if wall else []
    s = Scenario(family, telegram, modules=[*family_modules(options), *more, NewYearModule()])
    await s.start()
    try:
        # NY4: by the clock, unless a test is about waiting for a grown-up's word
        chosen(s, **{"wait_for_word": False, **settings})
        yield s
    finally:
        await s.stop()


def chosen(s: Scenario, **settings: Any) -> None:
    for name, value in settings.items():
        s.app.store.set_household_value("new_year", name, value)


def new_year(s: Scenario) -> NewYear:
    return s.app.services.get(keys.new_year)


async def page(s: Scenario, path: str = "/wall") -> str:
    """As a paired frame gets it."""
    async with web_client(s) as client:
        await frame(s, client)
        return (await client.get(path)).text


def read(page: str) -> str:
    """Its words."""
    return html.unescape(words(page)).replace("\u00a0", " ")
