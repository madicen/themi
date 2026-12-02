"""EM2b: modules declare their own kinds, through the loader, in every template. A kind's
outcomes teach the capacity baseline only when its row says so: Michael ignoring a pile of
email cards one evening doesn't make his evenings look low for his task nudges.
The clock starts on Wednesday 21 October 2026 at 09:00, Pacific time."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from tests.fakes.slack_api import FakeSlack
from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily
from tests.scenarios.harness import Scenario
from tests.scenarios.test_module_lists import build
from tests.scenarios.test_work_template import work_app
from themi import clock
from themi.channels.outbox import Priority
from themi.config import load_template
from themi.energy.model import EnergyModel


def model_of(app) -> EnergyModel:
    energy = app.services.energy
    assert isinstance(energy, EnergyModel)
    return energy


async def test_the_family_template_declares_its_modules_kinds(scenario: Scenario) -> None:
    kinds = model_of(scenario.app).kinds
    assert kinds.row("task") == "capacity"
    assert kinds.row("routine") == "capacity"
    assert kinds.row("meal") == "capacity_half"
    assert kinds.row("email") == "receptivity"
    assert kinds.row("server") == "neither"


def test_the_work_template_has_no_household_kinds(tmp_path: Path, fake_slack: FakeSlack) -> None:
    kinds = model_of(work_app(tmp_path, fake_slack).app).kinds
    assert kinds.row("task") == "capacity"
    assert "laundry" not in kinds.rows and "meal" not in kinds.rows


def test_the_empty_template_builds_with_core_kinds_only(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    app = build(family, fake_telegram, [], load_template("empty"))
    kinds = model_of(app).kinds
    assert kinds.row("chat") == "receptivity" and "task" not in kinds.rows


async def test_ignored_email_cards_leave_the_evening_as_it_was(scenario: Scenario) -> None:
    michael = scenario.member("Husband")
    clock.advance(timedelta(hours=10))  # 7 pm
    before = scenario.app.db.query("SELECT * FROM energy_baseline WHERE member_id = ?",
                                   (michael.id,))  # fmt: skip
    for n in range(5):
        await scenario.app.outbox.send(
            michael, f"New email {n}: invoice", priority=Priority.NORMAL, kind="email"
        )
    await scenario.advance(hours=4)
    assert scenario.app.services.outcomes is not None
    assert scenario.app.services.outcomes.expire() >= 1
    after = scenario.app.db.query("SELECT * FROM energy_baseline WHERE member_id = ?",
                                  (michael.id,))  # fmt: skip
    assert after == before
