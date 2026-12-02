"""EM8b: what works, in words; the shield's hint; the bundling offer's candidates."""

from __future__ import annotations

import re

import pytest

from tests.fixtures.family import SeededFamily
from tests.unit.test_receptivity import at, outcomes
from themi import clock
from themi.energy.model import EnergyModel
from themi.energy.receptivity import BUNDLE_FROM, MAX_CLAUSES, PART_FROM


@pytest.fixture
def model(family: SeededFamily) -> EnergyModel:
    energy = EnergyModel(family.store)
    energy.declare_kind("email", "receptivity")
    energy.declare_kind("task", "capacity")
    return energy


def test_nothing_to_say_yet(model: EnergyModel, family: SeededFamily) -> None:
    assert model.what_works(family.erin) == ""


def test_the_strongest_first_and_no_numbers(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 9))
    outcomes(family, "task", "morning", ["acted"] * 14, length="short")
    outcomes(family, "email", "morning", ["ignored"] * PART_FROM, length="long")
    outcomes(family, "email", "evening", ["acted"] * PART_FROM, length="long")
    words = model.what_works(family.erin)
    assert words and len(words.split("; ")) <= MAX_CLAUSES
    assert not re.search(r"\d", words)  # words only, never numbers
    assert "task nudges usually get done" in words


def test_under_the_reply_timing_switch(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 9))
    outcomes(family, "task", "morning", ["acted"] * 14, length="short")
    outcomes(family, "task", "morning", ["ignored"] * 14, length="long")
    erin = family.store.update_settings(
        family.erin, family.erin.id, tracking={"message_timing": False}
    )
    assert model.what_works(erin) == ""


def test_keep_it_short(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 9))
    assert not model.receptivity.keep_short(family.erin.id)
    outcomes(family, "task", "morning", ["acted"] * 14, length="short")
    outcomes(family, "task", "morning", ["ignored"] * 14, length="long")
    assert model.receptivity.keep_short(family.erin.id)


def test_bundle_candidates(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 9))
    outcomes(family, "email", "morning", ["ignored"] * BUNDLE_FROM)
    outcomes(family, "task", "morning", ["ignored"] * BUNDLE_FROM)  # tasks are never bundled
    assert model.receptivity.bundle_candidates(family.erin.id) == ["email"]
