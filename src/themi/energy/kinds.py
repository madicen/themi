"""Which outcomes teach which read (EM2b; the Energy Model Plan's kinds table).

An ignored email card says something about email cards, not about someone's energy. So each
outbox kind has a row: whether its outcomes teach the hour-of-week capacity baseline (fully,
or at half the step), only receptivity (EM8a), or neither.

Modules declare their own kinds (`Module.energy_kinds`, passed to `declare_kind` by the
loader); only the kinds core itself sends are listed here. An undeclared kind teaches
receptivity only, so a new module can't skew capacity by accident.
"""

from __future__ import annotations

import logging
from typing import Literal

log = logging.getLogger(__name__)

Row = Literal["capacity", "capacity_half", "receptivity", "neither"]
ROWS: tuple[Row, ...] = ("capacity", "capacity_half", "receptivity", "neither")
STEPS: dict[Row, float] = {
    "capacity": 1.0,
    "capacity_half": 0.5,
    "receptivity": 0.0,
    "neither": 0.0,
}
UNDECLARED: Row = "receptivity"

# What core sends (the channels, the agent, approvals, rules, backups).
CORE_KINDS: dict[str, Row] = {
    "chat": "receptivity",
    "approval": "receptivity",
    "not_ever": "receptivity",
    "rule": "receptivity",
    "praise": "receptivity",
    "system": "neither",
    "server": "neither",
    "slow_notice": "neither",
    "usage": "neither",
    "bundle_offer": "neither",  # EM8b: Themi's own offer
}


class KindTable:
    def __init__(self) -> None:
        self.rows: dict[str, Row] = dict(CORE_KINDS)

    def declare(self, kind: str, row: str) -> None:
        if row not in ROWS:
            raise ValueError(f"unknown row {row!r} for kind {kind!r}")
        known = self.rows.get(kind)
        if known is not None and known != row:
            log.warning("Kind %r declared as %s and %s; keeping %s", kind, known, row, known)
            return
        self.rows[kind] = row  # type: ignore[assignment]

    def row(self, kind: str) -> Row:
        return self.rows.get(kind, UNDECLARED)

    def step(self, kind: str) -> float:
        """How much of a full learning step this kind's outcome gives the baseline."""
        return STEPS[self.row(kind)]

    def teaches_receptivity(self, kind: str) -> bool:
        return self.row(kind) != "neither"
