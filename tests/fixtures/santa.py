"""The family with the wall and Santa on, on Christmas Eve (SN prompts)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.travel import FakeTravel
from tests.fakes.wiring import connector_options, family_modules
from tests.fixtures.family import SeededFamily
from tests.integration.test_wall_alerts import HOME
from tests.scenarios.harness import Scenario
from themi import clock
from themi.modules import Module
from themi_home import keys
from themi_home.santa import SantaModule
from themi_home.wall import WallModule

PACIFIC = ZoneInfo("America/Los_Angeles")


def eve(hour: int, minute: int = 0, day: int = 24, month: int = 12) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=PACIFIC)


def go(moment: datetime) -> None:
    clock.advance(moment - clock.now())


@asynccontextmanager
async def with_santa(
    family: SeededFamily,
    telegram: FakeTelegram,
    travel: FakeTravel | None = None,
    *,
    wall: bool = True,
    **fakes: Any,
) -> AsyncIterator[Scenario]:
    """Started, with home saved when there's a `travel`."""
    options = connector_options(**fakes, travel=travel, timezone=family.family.timezone)
    more: list[Module] = [WallModule()] if wall else []
    s = Scenario(family, telegram, **fakes, travel=travel,
                 modules=[*family_modules(options), *more, SantaModule()])  # fmt: skip
    await s.start()
    try:
        if travel is not None:
            travel.place(HOME, 37.700, -122.400)
            saved = s.app.services.maybe(keys.travel)
            assert saved is not None
            await saved.set_home(HOME)
        yield s
    finally:
        await s.stop()
