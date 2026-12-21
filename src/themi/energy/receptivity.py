"""Receptivity (EM8a): whether a kind of message tends to land, separately from energy.

Each proactive message keeps a few facts about itself (`prompt_outcomes`): the part of the
day, its length, the person's phrasing, its buttons, whether it went in a burst. From the
person's resolved outcomes, a smoothed acted-on rate per feature, as `outcomes.py` smooths
the baseline (a step of 1/(n+1), never below 0.1), each from the person's overall rate.
A feature speaks only from `SPEAKS_FROM` outcomes and a `GAP` from the overall rate; a
kind's part of the day from `PART_FROM`.

The outbox uses it to let a kind wait out the part of the day it does worst in, inside
the capacity window and the 24-hour limit; never to send sooner, more, or past the limit.
Numbers stay in this package; EM8b turns them into words.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.localtime import to_local, to_utc_iso

if TYPE_CHECKING:
    from themi.energy.model import EnergyModel

LEARNING_FLOOR = 0.1
SPEAKS_FROM = 12
PART_FROM = 8
GAP = 0.15
LOOK_BACK = timedelta(days=90)
SHORT, MEDIUM = 160, 500  # characters, as reactions count length
BURST = timedelta(minutes=10)
PARTS = (("night", 0, 5), ("morning", 5, 12), ("afternoon", 12, 17), ("evening", 17, 22),
         ("night", 22, 24))  # fmt: skip
LABELS = ("Due ", "To do:", "Check-in:")  # a task nudge's opening label


def part_of(moment: datetime, timezone: str) -> str:
    hour = to_local(moment, timezone).hour
    return next(name for name, start, end in PARTS if start <= hour < end)


def length_word(text: str) -> str:
    size = len(text.strip())
    return "short" if size <= SHORT else "medium-length" if size <= MEDIUM else "long"


def buttons_word(buttons: Any) -> str:
    try:
        rows = json.loads(buttons) if isinstance(buttons, str) else buttons or []
    except ValueError:
        rows = []
    count = sum(len(r) if isinstance(r, list) else 1 for r in rows)
    return "none" if count == 0 else "one" if count == 1 else "choice"


# EM8b: the words for a kind, for the line ("task nudges ...").
KIND_WORDS = {
    "task": "task nudges", "routine": "routine check-ins", "habit": "check-ins",
    "selfcare": "check-ins", "email": "email cards", "approval": "approval cards",
    "morning": "morning messages", "task_summary": "the evening list", "meal": "meal nudges",
    "travel": "travel heads-ups", "chat": "chat replies", "laundry": "laundry nudges",
    "vacuum": "vacuum nudges", "maintenance": "maintenance nudges", "reminder": "reminders",
    "relay": "messages passed on", "praise": "a warm word for things done",
    "medicine": "medicine nudges",
}  # fmt: skip
PART_WORDS = {"morning": "the morning", "afternoon": "the afternoon",
              "evening": "the evening", "night": "late at night"}  # fmt: skip
MAX_CLAUSES = 3
BUNDLE_BELOW, BUNDLE_FROM = 0.30, 20  # a kind mostly ignored, with enough to tell


@dataclass(frozen=True)
class Rate:
    rate: float
    n: int


class Receptivity:
    def __init__(self, model: EnergyModel) -> None:
        self.model = model
        self.db = model.db

    # ----- recording (from the outcome tracker) -------------------------------------------

    def facts(self, row: dict[str, Any], sent_at: datetime) -> dict[str, Any]:
        """What's kept about a message as it goes."""
        member = self.model.store.get_member(row["member_id"])
        text = str(row.get("sent_text") or row.get("text") or "")
        burst = self.db.scalar(
            "SELECT COUNT(*) FROM prompt_outcomes WHERE member_id = ? AND sent_at >= ? "
            "AND outbox_id IS NOT ?",
            (member.id, to_utc_iso(sent_at - BURST), row.get("id")),
        )
        return {
            "part": part_of(sent_at, self.model.timezone),
            "length": length_word(text),
            "phrasing": member.phrasing,
            "labelled": int(text.startswith(LABELS)),
            "buttons": buttons_word(row.get("buttons")),
            "burst": int(bool(burst)),
        }

    # ----- learning -----------------------------------------------------------------------

    def rates(self, member_id: int) -> tuple[Rate, dict[tuple[str, str], Rate]]:
        """The overall rate, and one per (feature, value): kind, part, length, phrasing,
        buttons, and kind by part ("kind@part")."""
        rows = self.db.query(
            "SELECT kind, outcome, acted_later, part, length, phrasing, buttons "
            "FROM prompt_outcomes WHERE member_id = ? AND outcome IS NOT NULL AND sent_at >= ? "
            "ORDER BY resolved_at, id",
            (member_id, to_utc_iso(clock.now() - LOOK_BACK)),
        )
        rows = [r for r in rows if self.model.kinds.teaches_receptivity(r["kind"])]
        overall = _smooth([_acted(r) for r in rows], 0.5)
        groups: dict[tuple[str, str], list[float]] = defaultdict(list)
        for r in rows:
            acted = _acted(r)
            groups[("kind", r["kind"])].append(acted)
            for feature in ("part", "length", "phrasing", "buttons"):
                if r[feature]:
                    groups[(feature, r[feature])].append(acted)
            if r["part"]:
                groups[("kind@part", f"{r['kind']}@{r['part']}")].append(acted)
        return overall, {key: _smooth(values, overall.rate) for key, values in groups.items()}

    def speaking(self, member_id: int) -> list[tuple[str, str, float]]:
        """Features with enough outcomes and a clear gap: (feature, value, gap), widest first."""
        overall, rates = self.rates(member_id)
        found = [
            (feature, value, rate.rate - overall.rate)
            for (feature, value), rate in rates.items()
            if feature != "kind@part" and rate.n >= SPEAKS_FROM
            and abs(rate.rate - overall.rate) >= GAP
        ]  # fmt: skip
        return sorted(found, key=lambda f: -abs(f[2]))

    def words(self, member_id: int) -> str:
        """What works, in words: at most three clauses, the strongest first; "" until
        something has earned a say (EM8b)."""
        clauses: list[str] = []
        for feature, value, gap in self.speaking(member_id):
            clause = _clause(feature, value, gap)
            if clause and clause not in clauses:
                clauses.append(clause)
        for kind in sorted({k for f, k, _ in self.speaking(member_id) if f == "kind"}):
            best = self.best_part(member_id, kind)
            if best is not None:
                clauses.append(f"{kind_words(kind)} land best in {PART_WORDS[best]}")
        return "; ".join(clauses[:MAX_CLAUSES])

    def keep_short(self, member_id: int) -> bool:
        """Short messages clearly do better for them (the shield's hint, EM8b)."""
        return any(
            f == "length" and (v, g > 0) in (("short", True), ("long", False))
            for f, v, g in self.speaking(member_id)
        )

    def bundle_candidates(self, member_id: int) -> list[str]:
        """Kinds mostly ignored, with enough outcomes to tell (EM8b's offer)."""
        _, rates = self.rates(member_id)
        return sorted(
            value
            for (feature, value), rate in rates.items()
            if feature == "kind" and rate.n >= BUNDLE_FROM and rate.rate < BUNDLE_BELOW
            and self.model.kinds.row(value) in ("receptivity", "capacity_half")
        )  # fmt: skip

    def best_part(self, member_id: int, kind: str) -> str | None:
        if self.worst_part(member_id, kind) is None:
            return None
        _, rates = self.rates(member_id)
        parts = {
            value.split("@", 1)[1]: rate.rate
            for (feature, value), rate in rates.items()
            if feature == "kind@part" and value.startswith(f"{kind}@") and rate.n >= PART_FROM
        }
        return max(parts, key=lambda p: parts[p])

    def worst_part(self, member_id: int, kind: str) -> str | None:
        """The part of the day a kind clearly does worst in for them, if any."""
        _, rates = self.rates(member_id)
        parts = {
            value.split("@", 1)[1]: rate
            for (feature, value), rate in rates.items()
            if feature == "kind@part" and value.startswith(f"{kind}@") and rate.n >= PART_FROM
        }
        if len(parts) < 2:
            return None
        worst = min(parts, key=lambda p: parts[p].rate)
        best = max(parts.values(), key=lambda r: r.rate)
        return worst if best.rate - parts[worst].rate >= GAP else None


def kind_words(kind: str) -> str:
    return KIND_WORDS.get(kind, f"{kind.replace('_', ' ')} messages")


def _clause(feature: str, value: str, gap: float) -> str | None:
    good = gap > 0
    if feature == "kind":
        return f"{kind_words(value)} {'usually get done' if good else 'often wait'}"
    if feature == "length":
        if value == "short":
            return "short ones do better than long ones" if good else None
        if value == "long":
            return None if good else "long ones tend to wait"
        return None
    if feature == "phrasing":
        return f"{value} wording {'does better' if good else 'lands less well'}"
    if feature == "buttons":
        if value == "none":
            return None if good else "ones with a button to tap do better"
        return "ones with a button to tap do better" if good else None
    if feature == "part":
        return f"messages in {PART_WORDS[value]} {'usually land' if good else 'often wait'}"
    return None


def _acted(row: dict[str, Any]) -> float:
    return 1.0 if row["outcome"] == "acted" or row["acted_later"] else 0.0


def _smooth(values: list[float], start: float) -> Rate:
    rate = start
    for n, value in enumerate(values):
        rate += max(LEARNING_FLOOR, 1 / (n + 1)) * (value - rate)
    return Rate(rate, len(values))
