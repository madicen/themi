"""Calibration (EM7): checking the read against moments when the truth is known.

A moment is when someone shows how they're doing: they state a level, ask for fewer things,
end a body double session, or start burnout mode or a sick spell. Each one keeps the band
the model read just before (low, steady, some, good), what they showed, and the inputs that
were on, for a year. Stated levels and session endings also nudge that hour's baseline as an
outcome does, and feed the learned modifiers.

`check` is for Michael at the command line (`themi energy check`): per person, how often the
read's band matched, and how often it would have without each input. Counts and bands only;
nothing of it reaches the chat or the website.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import replace
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.accounts import Member
from themi.energy.model import apply_states, band_for, hour_of_week, prior
from themi.localtime import to_utc_iso

if TYPE_CHECKING:
    from themi.energy.model import EnergyModel

KEEP = timedelta(days=365)
LEAD_UP = timedelta(days=3)
# What each moment showed, and the target its baseline nudge moves towards (None: no nudge).
SHOWN_TARGETS: dict[str, float | None] = {
    "low": 35.0,  # a stated low day
    "medium": 55.0,
    "high": 75.0,
    "finished": 70.0,  # a body double finished
    "stopped": 40.0,
    "left": 30.0,
    "overwhelmed": None,  # asked for fewer things: no nudge (the day hint already pulls)
    "burnout": None,  # a state: it stops learning instead
    "sick": None,
}
MATCHES = {  # which bands count as right for what was shown
    "low": {"low"},
    "overwhelmed": {"low"},
    "burnout": {"low"},
    "sick": {"low"},
    "stopped": {"low"},
    "left": {"low"},
    "medium": {"steady"},
    "high": {"some", "good"},
    "finished": {"steady", "some", "good"},
}
LEARNING_FLOOR = 0.1


class Calibration:
    def __init__(self, model: EnergyModel) -> None:
        self.model = model
        self.db = model.db

    # ----- recording --------------------------------------------------------------------

    def moment(self, member: Member, kind: str, shown: str, band: str, inputs: list[str]) -> None:
        now = clock.now()
        self.db.execute(
            "INSERT INTO energy_calibration (member_id, kind, shown, band, inputs, at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (member.id, kind, shown, band, json.dumps(sorted(inputs)), to_utc_iso(now)),
        )
        self.db.execute("DELETE FROM energy_calibration WHERE at < ?", (to_utc_iso(now - KEEP),))

    def nudge(self, member: Member, shown: str, read: float, at: datetime) -> None:
        """A stated level or a session's end teaches that hour, as an outcome does, and the
        modifiers learn from what the read missed. Never in a state."""
        target = SHOWN_TARGETS.get(shown)
        if target is None or self.model.in_state(member.id, at):
            return
        hour = hour_of_week(at, self.model.timezone)
        cell = self.db.one(
            "SELECT mean, n FROM energy_baseline WHERE member_id = ? AND hour_of_week = ?",
            (member.id, hour),
        )
        mean, n = (cell["mean"], cell["n"]) if cell else (prior(hour), 0)
        mean += max(LEARNING_FLOOR, 1 / (n + 1)) * (target - mean)
        self.db.execute(
            "INSERT INTO energy_baseline (member_id, hour_of_week, mean, n, updated_at) "
            "VALUES (?, ?, ?, ?, ?) ON CONFLICT(member_id, hour_of_week) DO UPDATE SET "
            "mean = excluded.mean, n = excluded.n, updated_at = excluded.updated_at",
            (member.id, hour, mean, n + 1, to_utc_iso(clock.now())),
        )
        self.model.modifiers.observe(member.id, at, target - read)

    # ----- the check --------------------------------------------------------------------

    def read_without(self, member: Member, at: datetime, input_name: str | None) -> str:
        """The band the model reads at `at`, with one input switched off (None: as it is)."""
        if input_name is not None:
            member = replace(member, tracking={**member.tracking, input_name: False})
        value = self.model.before_states(member, at)
        states = [
            s for s in self.model.states_between(member, at, at) if s.covers(at)
        ] if member.tracks("text_notes") else []  # fmt: skip
        return band_for(apply_states(value, states, at, self.model.held(member, states)))

    def check(self, days: int = 30) -> list[dict[str, Any]]:
        """Per person: moments, how many the band matched, and the same without each input
        (re-read now for each moment's time, so today's learned baseline stands in)."""
        since = to_utc_iso(clock.now() - timedelta(days=days))
        report = []
        for member in self.model.store.list_members():
            rows = self.db.query(
                "SELECT * FROM energy_calibration WHERE member_id = ? AND at >= ? ORDER BY at",
                (member.id, since),
            )
            if not rows:
                continue
            matched = sum(r["band"] in MATCHES.get(r["shown"], set()) for r in rows)
            without: Counter[str] = Counter()
            inputs = sorted({i for r in rows for i in json.loads(r["inputs"])})
            for name in inputs:
                for r in rows:
                    at = datetime.fromisoformat(r["at"]) - timedelta(seconds=1)
                    band = self.read_without(member, at, name)
                    without[name] += band in MATCHES.get(r["shown"], set())
            report.append(
                {
                    "member": member.name,
                    "moments": len(rows),
                    "matched": matched,
                    "without": dict(without),
                }
            )
        return report


def check_text(report: list[dict[str, Any]], days: int) -> str:
    if not report:
        return f"No calibration moments in the last {days} days."
    lines = [f"Calibration, the last {days} days (bands only; never shown to anyone):"]
    for person in report:
        lines.append(
            f"- {person['member']}: {person['matched']} of {person['moments']} moments matched"
        )
        for name, count in sorted(person["without"].items()):
            lines.append(f"    without {name}: {count} of {person['moments']}")
    return "\n".join(lines)
