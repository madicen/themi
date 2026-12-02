"""EM8a: receptivity, learned per person and feature, apart from energy."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tests.fixtures.family import SeededFamily
from themi import clock
from themi.channels.outbox import Priority
from themi.energy.model import EnergyModel
from themi.energy.receptivity import GAP, PART_FROM, buttons_word, length_word, part_of
from themi.energy.windows import EnergyReceptivity

PACIFIC = ZoneInfo("America/Los_Angeles")
TZ = "America/Los_Angeles"


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=PACIFIC)


@pytest.fixture
def model(family: SeededFamily) -> EnergyModel:
    energy = EnergyModel(family.store)
    energy.declare_kind("email", "receptivity")
    energy.declare_kind("task", "capacity")
    return energy


def outcomes(family: SeededFamily, kind: str, part: str, results: list[str], **facts: str) -> None:
    for n, result in enumerate(results):
        stamp = (at(1, 9) + timedelta(hours=n)).isoformat()
        family.db.execute(
            "INSERT INTO prompt_outcomes (member_id, kind, sent_at, hour_of_week, respond_by, "
            "outcome, resolved_at, part, length, phrasing, buttons) "
            "VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?)",
            (family.erin.id, kind, stamp, stamp, result, stamp, part,
             facts.get("length", "short"), "plain", facts.get("buttons", "none")),
        )  # fmt: skip


def test_the_words_for_facts() -> None:
    assert part_of(at(21, 9), TZ) == "morning" and part_of(at(21, 23), TZ) == "night"
    assert length_word("x" * 100) == "short" and length_word("x" * 600) == "long"
    assert buttons_word("[]") == "none"
    assert buttons_word('[[{"text": "Done"}]]') == "one"
    assert buttons_word('[[{"t": 1}, {"t": 2}]]') == "choice"


def test_silent_until_there_are_enough(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 9))
    outcomes(family, "email", "morning", ["ignored"] * 5)
    outcomes(family, "email", "evening", ["acted"] * 5)
    assert model.receptivity.worst_part(family.erin.id, "email") is None
    assert model.receptivity.speaking(family.erin.id) == []


def test_a_kinds_worst_part_of_the_day(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 9))
    outcomes(family, "email", "morning", ["ignored"] * PART_FROM)
    outcomes(family, "email", "evening", ["acted"] * PART_FROM)
    assert model.receptivity.worst_part(family.erin.id, "email") == "morning"
    assert model.receptivity.worst_part(family.erin.id, "task") is None


def test_features_that_speak(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 9))
    outcomes(family, "task", "morning", ["acted"] * 14, length="short")
    outcomes(family, "task", "morning", ["ignored"] * 14, length="long")
    speaking = {(f, v): gap for f, v, gap in model.receptivity.speaking(family.erin.id)}
    assert speaking[("length", "short")] >= GAP and speaking[("length", "long")] <= -GAP


def test_acted_later_counts(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 9))
    outcomes(family, "task", "morning", ["snoozed"] * 14)
    family.db.execute("UPDATE prompt_outcomes SET acted_later = 1")
    overall, _ = model.receptivity.rates(family.erin.id)
    assert overall.rate > 0.9


def test_a_kind_waits_out_its_worst_part(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 9))
    outcomes(family, "email", "morning", ["ignored"] * PART_FROM)
    outcomes(family, "email", "afternoon", ["acted"] * PART_FROM)
    receptivity = EnergyReceptivity(model)
    when = receptivity.not_before(family.erin, Priority.NORMAL, at(21, 9), "email")
    assert part_of(when, TZ) != "morning" and when <= at(21, 9) + timedelta(days=1)
    assert receptivity.not_before(family.erin, Priority.NORMAL, at(21, 9), "task") == at(21, 9)
    assert receptivity.not_before(family.erin, Priority.URGENT, at(21, 9), "email") == at(21, 9)


def test_never_sooner(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 9))
    outcomes(family, "email", "morning", ["acted"] * PART_FROM)
    outcomes(family, "email", "evening", ["ignored"] * PART_FROM)
    receptivity = EnergyReceptivity(model)
    assert receptivity.not_before(family.erin, Priority.NORMAL, at(21, 9), "email") >= at(21, 9)
