"""EM2b: re-learning the baselines once, through the kinds table, keeping corrections."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from tests.fixtures.family import SeededFamily
from themi import clock
from themi.energy.kinds import KindTable
from themi.energy.model import EnergyModel, prior
from themi.energy.outcomes import OutcomeTracker
from themi.energy.relearn import relearn, relearn_once, replay
from themi.energy.week import correct

PACIFIC = ZoneInfo("America/Los_Angeles")


@pytest.fixture
def kinds() -> KindTable:
    table = KindTable()
    table.declare("task", "capacity")
    table.declare("email", "receptivity")
    return table


def outcome(family: SeededFamily, kind: str, hour: int, outcome: str, day: int = 21) -> dict:
    sent = datetime(2026, 10, day, 10, tzinfo=PACIFIC).isoformat()
    row_id = family.db.execute(
        "INSERT INTO prompt_outcomes (member_id, kind, sent_at, hour_of_week, respond_by, "
        "outcome, resolved_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (family.erin.id, kind, sent, hour, sent, outcome, sent),
    )
    row = family.db.one("SELECT * FROM prompt_outcomes WHERE id = ?", (row_id,))
    assert row is not None
    return row


def learn_old_style(family: SeededFamily, rows: list[dict]) -> None:
    """How the baseline was taught before EM2b: every kind, full steps."""
    tracker = OutcomeTracker(family.store)
    for row in rows:
        tracker.learn(row["member_id"], row["hour_of_week"], row["outcome"])


def cells(family: SeededFamily) -> dict[int, float]:
    return {
        r["hour_of_week"]: r["mean"]
        for r in family.db.query("SELECT hour_of_week, mean FROM energy_baseline")
    }


def test_replaying_drops_what_email_taught(family: SeededFamily, kinds: KindTable) -> None:
    clock.freeze(datetime(2026, 12, 2, 9, tzinfo=PACIFIC))
    rows = [outcome(family, "email", 58, "ignored") for _ in range(4)]
    rows += [outcome(family, "task", 59, "acted")]
    learn_old_style(family, rows)
    assert 58 in cells(family)
    assert relearn(family.db, kinds) == 5
    after = cells(family)
    assert 58 not in after  # nothing about energy was learned at 10 am from email
    assert after[59] == pytest.approx(75.0)  # the task's first outcome, a full step


def test_replaying_live_learning_gives_the_same_cells(
    family: SeededFamily, kinds: KindTable
) -> None:
    clock.freeze(datetime(2026, 12, 2, 9, tzinfo=PACIFIC))
    tracker = OutcomeTracker(family.store, kinds)
    steps = [("task", "acted"), ("task", "ignored"), ("email", "ignored"), ("task", "snoozed")]
    rows = [outcome(family, k, 60, o) for k, o in steps]
    for row in rows:
        tracker._resolve(row, row["outcome"])  # live, as EM2b learns
    live = cells(family)
    replayed = replay(family.db, rows, kinds, states=True)
    assert {h: m for (_, h), (m, _) in replayed.items()} == pytest.approx(live)


def test_corrections_are_kept(family: SeededFamily, kinds: KindTable) -> None:
    clock.freeze(datetime(2026, 12, 2, 9, tzinfo=PACIFIC))
    model = EnergyModel(family.store)
    correct(model, family.erin, 1, "evening", better=True)  # Tuesday evenings: better
    before = cells(family)
    relearn(family.db, kinds)
    assert cells(family) == pytest.approx(before)
    assert all(v > prior(h % 24) for h, v in cells(family).items())


def test_state_days_are_skipped(family: SeededFamily, kinds: KindTable) -> None:
    clock.freeze(datetime(2026, 10, 21, 9, tzinfo=PACIFIC))
    EnergyModel(family.store).state(family.erin, "burnout", True)
    clock.freeze(datetime(2026, 12, 2, 9, tzinfo=PACIFIC))
    rows = [outcome(family, "task", 61, "ignored", day=22)]
    learn_old_style(family, rows)
    relearn(family.db, kinds)
    assert 61 not in cells(family)


def test_it_runs_once_and_keeps_a_backup(family: SeededFamily, kinds: KindTable) -> None:
    clock.freeze(datetime(2026, 12, 2, 9, tzinfo=PACIFIC))
    learn_old_style(family, [outcome(family, "task", 62, "acted")])
    relearn_once(family.db, kinds)
    assert relearn(family.db, kinds) is None
    assert family.db.scalar("SELECT COUNT(*) FROM energy_baseline_backup_20261202") == 1
    once = cells(family)
    assert relearn(family.db, kinds, force=True) == 1
    assert cells(family) == pytest.approx(once)  # again gives the same, from the backup
