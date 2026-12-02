"""Learned modifiers (EM6): small offsets for conditions a person's own days show matter.

A condition is something true or not of a person's day: a gray stretch, a hot day, an early
dark, a late night before, a heavy day before. Modules register them (`add_condition`), each
under a switch. Each time an outcome that tests energy resolves, its residual (the
outcome's target minus the read when the message went) is added to a running mean for every
condition that held that day. A condition counts only once it has `MIN_DAYS` days and a mean
at least `MIN_POINTS` from zero, and never by more than `CAP` (`TOTAL_CAP` together). Until
then it's zero: no condition is assumed to matter.

Numbers stay in this package, like the rest of the model.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, datetime
from typing import TYPE_CHECKING

from themi import clock
from themi.accounts import Member
from themi.localtime import to_local, to_utc_iso

if TYPE_CHECKING:
    from themi.energy.model import EnergyModel

log = logging.getLogger(__name__)

MIN_DAYS = 10
MIN_POINTS = 5.0
CAP = 8.0
TOTAL_CAP = 12.0

Condition = Callable[[Member, date], bool]


class Modifiers:
    def __init__(self, model: EnergyModel) -> None:
        self.model = model
        self.db = model.db
        self.conditions: list[tuple[str, Condition, str | None]] = []

    def add(self, name: str, condition: Condition, input_name: str | None) -> None:
        """`input_name`: the switch that governs it (a core one, or one a module declared);
        None for a household one the module governs itself (the weather's)."""
        self.conditions.append((name, condition, input_name))

    def active(self, member: Member, day: date) -> list[str]:
        known = set(self.model.store.tracking_inputs())
        held = []
        for name, condition, input_name in self.conditions:
            if input_name is not None and (
                input_name not in known or not member.tracks(input_name)
            ):
                continue
            try:
                if condition(member, day):
                    held.append(name)
            except Exception:
                log.warning("The %s condition failed", name, exc_info=True)
        return held

    # ----- learning ---------------------------------------------------------------------

    def observe(self, member_id: int, sent_at: datetime, residual: float) -> None:
        member = self.model.store.get_member(member_id)
        day = to_local(sent_at, self.model.timezone).date()
        for name in self.active(member, day):
            row = self.db.one(
                "SELECT mean, n, days, last_day FROM energy_modifiers "
                "WHERE member_id = ? AND condition = ?",
                (member_id, name),
            )
            mean, n, days, last = (
                (row["mean"], row["n"], row["days"], row["last_day"]) if row else (0.0, 0, 0, "")
            )
            mean += (residual - mean) / (n + 1)
            days += 1 if last != day.isoformat() else 0
            self.db.execute(
                "INSERT INTO energy_modifiers (member_id, condition, mean, n, days, last_day, "
                "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(member_id, condition) "
                "DO UPDATE SET mean = excluded.mean, n = excluded.n, days = excluded.days, "
                "last_day = excluded.last_day, updated_at = excluded.updated_at",
                (member_id, name, mean, n + 1, days, day.isoformat(), to_utc_iso(clock.now())),
            )

    # ----- applying ---------------------------------------------------------------------

    def learned(self, member: Member) -> dict[str, float]:
        """The conditions that have earned a say, with their capped offsets."""
        rows = self.db.query(
            "SELECT condition, mean FROM energy_modifiers WHERE member_id = ? AND days >= ?",
            (member.id, MIN_DAYS),
        )
        return {
            r["condition"]: max(-CAP, min(CAP, r["mean"]))
            for r in rows
            if abs(r["mean"]) >= MIN_POINTS
        }

    def offset(
        self, member: Member, moment: datetime, learned: dict[str, float] | None = None
    ) -> float:
        learned = self.learned(member) if learned is None else learned
        if not learned:
            return 0.0  # nothing learned: no condition is even looked at
        day = to_local(moment, self.model.timezone).date()
        total = sum(learned[c] for c in self.active(member, day) if c in learned)
        return max(-TOTAL_CAP, min(TOTAL_CAP, total))
