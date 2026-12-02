"""EM7: calibration moments, their baseline nudges, and the check (bands only)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tests.fixtures.family import SeededFamily
from themi import clock
from themi.energy.calibration import check_text
from themi.energy.model import EnergyModel, hour_of_week, prior

PACIFIC = ZoneInfo("America/Los_Angeles")
TZ = "America/Los_Angeles"


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=PACIFIC)


@pytest.fixture
def model(family: SeededFamily) -> EnergyModel:
    return EnergyModel(family.store)


def moments(family: SeededFamily) -> list[dict]:
    return family.db.query("SELECT kind, shown, band, inputs FROM energy_calibration ORDER BY id")


def cell(family: SeededFamily, moment: datetime) -> dict | None:
    return family.db.one(
        "SELECT mean, n FROM energy_baseline WHERE member_id = ? AND hour_of_week = ?",
        (family.erin.id, hour_of_week(moment, TZ)),
    )


def test_a_stated_level_is_a_moment_with_the_band_read_before(
    model: EnergyModel, family: SeededFamily
) -> None:
    clock.freeze(at(21, 11))
    model.record(family.erin, "text_note", -3, "long call")  # a low stretch now
    model.record(family.erin, "day_level", -1, "low energy day")
    [m] = moments(family)
    assert (m["kind"], m["shown"], m["band"]) == ("stated", "low", "low")
    assert "text_notes" in json.loads(m["inputs"])


def test_it_nudges_that_hours_baseline(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 11))
    model.record(family.erin, "day_level", 1, "high energy day")
    learned = cell(family, at(21, 11))
    assert learned is not None and learned["n"] == 1
    assert learned["mean"] == pytest.approx(75.0)  # the first step goes all the way


def test_no_nudge_in_a_state(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 10))
    model.state(family.erin, "burnout", True)
    clock.freeze(at(21, 11))
    model.record(family.erin, "day_level", -1, "low")
    assert cell(family, at(21, 11)) is None
    assert [m["kind"] for m in moments(family)] == ["burnout", "stated"]


def test_session_endings(model: EnergyModel, family: SeededFamily) -> None:
    model.declare_input("things_done", "Things done", "things done", ("done", "session"))
    clock.freeze(at(21, 11))
    model.record(family.erin, "session", 1.0, "body double finished")
    model.record(family.erin, "session", 0.5, "cooking finished")  # not a moment
    assert [(m["kind"], m["shown"]) for m in moments(family)] == [("session", "finished")]


def test_overwhelm_is_a_moment_without_a_nudge(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 11))
    model.record(family.erin, "day_hint", -1, "too much today")
    assert [m["shown"] for m in moments(family)] == ["overwhelmed"]
    assert cell(family, at(21, 11)) is None


def test_the_check_counts_bands_only(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 9))
    model.record(family.erin, "day_level", 0, "medium")  # 9 am reads steady: a match
    clock.freeze(at(22, 9))
    model.record(family.erin, "text_note", -3, "rough night")
    clock.freeze(at(22, 9, 5))
    model.record(family.erin, "day_level", 1, "high actually")  # read low: no match
    report = model.calibration.check(30)
    [erin] = report
    assert erin["member"] == family.erin.name and erin["moments"] == 2 and erin["matched"] == 1
    assert "text_notes" in erin["without"]
    text = check_text(report, 30)
    assert "1 of 2 moments matched" in text


def test_kept_a_year(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 9))
    model.record(family.erin, "day_level", 0, "medium")
    clock.advance(timedelta(days=366))
    model.record(family.erin, "day_level", 0, "medium")
    assert len(moments(family)) == 1


def test_a_read_without_an_input(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 11))
    model.record(family.erin, "text_note", -3, "long call")
    assert model.calibration.read_without(family.erin, at(21, 11), None) == "low"
    assert prior(11) == 65  # without the note, the prior: the start of "some"
    assert model.calibration.read_without(family.erin, at(21, 11), "text_notes") == "some"
