"""EM4: an inferred day level, from signs of overwhelm, pulls that day gently low."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tests.fixtures.family import SeededFamily
from themi import clock
from themi.energy.model import (
    DAY_HINT_TARGET,
    DAY_HINT_WEIGHT,
    DAY_LEVEL_TARGETS,
    DAY_LEVEL_WEIGHT,
    EnergyModel,
    prior,
)

PACIFIC = ZoneInfo("America/Los_Angeles")


def at(day: int, hour: int) -> datetime:
    return datetime(2026, 10, day, hour, tzinfo=PACIFIC)


@pytest.fixture
def model(family: SeededFamily) -> EnergyModel:
    return EnergyModel(family.store)


def test_a_hint_pulls_today_gently_low(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 11))
    model.record(family.erin, "day_hint", -1, "too much today")
    expected = DAY_HINT_WEIGHT * DAY_HINT_TARGET + (1 - DAY_HINT_WEIGHT) * prior(11)
    assert model.capacity(family.erin) == pytest.approx(expected)
    assert model.suggested_level(family.erin) == "low"


def test_a_stated_level_wins(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 10))
    model.record(family.erin, "day_hint", -1, "too much today")
    clock.advance(timedelta(minutes=5))
    model.record(family.erin, "day_level", 1, "high energy day actually")
    clock.freeze(at(21, 11))
    expected = DAY_LEVEL_WEIGHT * DAY_LEVEL_TARGETS[1] + (1 - DAY_LEVEL_WEIGHT) * prior(11)
    assert model.capacity(family.erin) == pytest.approx(expected)
    assert model.suggested_level(family.erin) == "high"


def test_gone_the_next_day(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 11))
    model.record(family.erin, "day_hint", -1, "too much today")
    clock.freeze(at(22, 11))
    assert model.capacity(family.erin) == pytest.approx(prior(11))


def test_the_switch(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 11))
    erin = family.store.update_settings(family.erin, family.erin.id, tracking={"text_notes": False})
    assert not model.record(erin, "day_hint", -1, "too much today")
    assert model.capacity(erin) == pytest.approx(prior(11))
