"""Re-learning the hour-of-week baselines through the kinds table (EM2b), once.

Until EM2b every outcome taught the capacity baseline, whatever its kind, and burnout days
taught it too. This replays the stored outcomes in order with today's rules: only kinds
that test energy, at their row's step, and nothing sent while someone was in a state.

The My week page's corrections ("Tuesday evenings are better") were never stored on their
own, only folded into the cells. So each cell keeps its difference from a replay under the
old rules (every kind, no states), which is where corrections live, on top of the new
replay. The cells from before go to `energy_baseline_backup_<YYYYMMDD>` first, and
`energy_relearns` records that it ran, so it runs once.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from themi import clock
from themi.energy.kinds import KindTable
from themi.energy.model import in_state, prior
from themi.energy.outcomes import LEARNING_FLOOR, TARGETS
from themi.localtime import to_utc_iso
from themi.storage.db import Database

log = logging.getLogger(__name__)

Cells = dict[tuple[int, int], tuple[float, int]]  # (member, hour) -> (mean, n)


def replay(
    db: Database, rows: Iterable[dict[str, Any]], kinds: KindTable | None, states: bool
) -> Cells:
    """The cells `rows` (resolved outcomes, oldest first) teach. `kinds` None: every kind at
    a full step (the old rules); `states`: skip outcomes sent in a state."""
    cells: Cells = {}
    for row in rows:
        weight = 1.0 if kinds is None else kinds.step(row["kind"])
        if weight <= 0:
            continue
        sent = datetime.fromisoformat(row["sent_at"])
        if states and in_state(db, row["member_id"], sent):
            continue
        key = (row["member_id"], row["hour_of_week"])
        mean, n = cells.get(key, (prior(row["hour_of_week"]), 0))
        rate = max(LEARNING_FLOOR, 1 / (n + 1)) * weight
        cells[key] = (mean + rate * (TARGETS[row["outcome"]] - mean), n + 1)
    return cells


def already(db: Database) -> bool:
    return bool(db.scalar("SELECT COUNT(*) FROM energy_relearns"))


def relearn(db: Database, kinds: KindTable, *, force: bool = False) -> int | None:
    """Replay the outcomes into new cells. Returns how many outcomes were replayed, or
    None when it had already run (and `force` wasn't given)."""
    first = db.one("SELECT * FROM energy_relearns ORDER BY id LIMIT 1")
    if first is not None and not force:
        return None
    now = clock.now()
    rows = db.query(
        "SELECT member_id, kind, sent_at, hour_of_week, outcome, resolved_at "
        "FROM prompt_outcomes WHERE outcome IS NOT NULL ORDER BY resolved_at, id"
    )
    if first is None:  # the cells now were all taught under the old rules
        backup = f"energy_baseline_backup_{now:%Y%m%d}"
        db.execute(f"DROP TABLE IF EXISTS {backup}")
        db.execute(f"CREATE TABLE {backup} AS SELECT * FROM energy_baseline")
        before = rows
    else:  # again (--force): from the first run's cells, and the outcomes they knew
        backup = first["backup_table"]
        before = [r for r in rows if r["resolved_at"] and r["resolved_at"] <= first["at"]]
    old = {
        (r["member_id"], r["hour_of_week"]): (r["mean"], r["n"])
        for r in db.query(f"SELECT member_id, hour_of_week, mean, n FROM {backup}")
    }
    blind = replay(db, before, None, states=False)
    new = replay(db, rows, kinds, states=True)
    cells: Cells = {}
    for key in set(old) | set(new):
        hour = key[1]
        start = prior(hour)
        mean, n = new.get(key, (start, 0))
        if key in old:  # its corrections (and drift) over the old rules' replay
            old_mean, old_n = old[key]
            mean += old_mean - blind.get(key, (start, 0))[0]
            n = max(n, old_n - blind.get(key, (start, 0))[1])
        if n == 0 and abs(mean - start) < 1e-9:
            continue  # nothing learned and nothing corrected: the prior stands
        cells[key] = (max(0.0, min(100.0, mean)), n)
    stamp = to_utc_iso(now)
    with db.transaction():
        db.execute("DELETE FROM energy_baseline")
        for (member_id, hour), (mean, n) in sorted(cells.items()):
            db.execute(
                "INSERT INTO energy_baseline (member_id, hour_of_week, mean, n, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (member_id, hour, mean, n, stamp),
            )
        db.execute(
            "INSERT INTO energy_relearns (at, backup_table, outcomes) VALUES (?, ?, ?)",
            (stamp, backup, len(rows)),
        )
    log.info("Re-learned the energy baselines from %s outcomes (backup %s)", len(rows), backup)
    return len(rows)


def relearn_once(db: Database, kinds: KindTable) -> None:
    """For the energy job: the first run after EM2b's update re-learns, later runs don't."""
    if not already(db):
        relearn(db, kinds)
