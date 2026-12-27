"""What came of each message Themi started, and what that teaches the baseline.

- When a normal or low-priority message goes out, it's recorded with the hour
  of the week it was sent and a respond-by time for its kind.
- The person's next reply, tap or reaction resolves the most relevant open
  message: "acted" (a "not now", 💤 or snooze button: "snoozed").
- Silence past the respond-by time is "ignored" (a scheduler job).
- Each outcome nudges the baseline for that hour toward a target: acted 75,
  snoozed 45, ignored 25. The step is 1/(n+1), never below 0.1, so early
  outcomes move it quickly and later ones keep it current without swinging it.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any, Literal

from themi import clock
from themi.accounts import AccountStore, Member
from themi.channels.events import InboundEvent
from themi.channels.surfaces import on_a_page
from themi.energy.kinds import KindTable
from themi.energy.model import band_for, hour_of_week, in_state, prior
from themi.localtime import to_utc_iso

log = logging.getLogger(__name__)

Outcome = Literal["acted", "snoozed", "ignored"]
TARGETS: dict[Outcome, float] = {"acted": 75.0, "snoozed": 45.0, "ignored": 25.0}
LEARNING_FLOOR = 0.1
DEFAULT_TIMEOUT = timedelta(hours=3)
ACTED_LATER_WITHIN = timedelta(days=1)  # EM8a
TIMEOUTS = {
    "approval": timedelta(hours=6),
    "rule": timedelta(hours=12),
    "meal": timedelta(hours=2),
    "laundry": timedelta(hours=3),
    "vacuum": timedelta(hours=3),
    "task": timedelta(hours=8),
    "maintenance": timedelta(hours=24),
    "habit": timedelta(hours=12),
    "relay": timedelta(hours=8),
}
SNOOZE_WORDS = frozenset({"not now", "later", "maybe later", "not yet", "💤"})
SNOOZE_REACTIONS = frozenset({"💤", "⏰"})


class OutcomeTracker:
    def __init__(self, store: AccountStore, kinds: KindTable | None = None) -> None:
        self.store = store
        self.db = store.db
        self.kinds = kinds if kinds is not None else KindTable()  # EM2b
        # EM6: the energy read when a message goes (internal), and who learns from residuals
        self.read: Callable[[int], float] | None = None
        # EM8a: what a message was like, for receptivity (the energy model's `facts`)
        self.facts: Callable[[dict[str, Any], datetime], dict[str, Any]] | None = None
        self.residual_listeners: list[Callable[[int, datetime, float], None]] = []

    @property
    def timezone(self) -> str:
        family = self.store.get_family()
        return family.timezone if family else "UTC"

    # ----- recording ----------------------------------------------------------

    def on_sent(self, row: dict[str, Any], message_id: int | None) -> None:
        """Outbox listener: a proactive message just went out."""
        if row["priority"] not in ("normal", "low"):
            return
        sent_at = clock.now()
        capacity = self._read(row["member_id"])
        self.db.execute(
            "INSERT OR IGNORE INTO prompt_outcomes (member_id, outbox_id, telegram_message_id, "
            "kind, sent_at, hour_of_week, respond_by, capacity, capacity_band, unseen) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                row["member_id"],
                row["id"],
                message_id,
                row["kind"],
                to_utc_iso(sent_at),
                hour_of_week(sent_at, self.timezone),
                to_utc_iso(sent_at + TIMEOUTS.get(row["kind"], DEFAULT_TIMEOUT)),
                capacity,
                band_for(capacity) if capacity is not None else None,
                int(on_a_page(message_id)),
            ),
        )
        self._record_facts(row, sent_at)  # EM8a

    def seen(self, member_id: int, message_ids: list[int]) -> None:
        """CH2: a page has just shown them these. Nothing told them before, so the time to
        answer starts now; one never seen is never "ignored"."""
        now = clock.now()
        marks = ", ".join("?" * len(message_ids))
        for row in self.db.query(
            "SELECT id, kind FROM prompt_outcomes WHERE member_id = ? AND unseen = 1 "
            f"AND telegram_message_id IN ({marks})",
            (member_id, *message_ids),
        ):
            until = now + TIMEOUTS.get(row["kind"], DEFAULT_TIMEOUT)
            self.db.execute(
                "UPDATE prompt_outcomes SET unseen = 0, respond_by = ? WHERE id = ?",
                (to_utc_iso(until), row["id"]),
            )

    def _record_facts(self, row: dict[str, Any], sent_at: datetime) -> None:
        if self.facts is None:
            return
        try:
            facts = self.facts(row, sent_at)
        except Exception:
            log.warning("No receptivity facts for outbox %s", row.get("id"), exc_info=True)
            return
        self.db.execute(
            "UPDATE prompt_outcomes SET part = ?, length = ?, phrasing = ?, labelled = ?, "
            "buttons = ?, burst = ? WHERE outbox_id = ?",
            (facts["part"], facts["length"], facts["phrasing"], facts["labelled"],
             facts["buttons"], facts["burst"], row["id"]),
        )  # fmt: skip

    def acted_later(self, outbox_id: int | None) -> None:
        """EM8a: a snoozed message whose task got done within a day counts as acted, later."""
        if outbox_id is None:
            return
        self.db.execute(
            "UPDATE prompt_outcomes SET acted_later = 1 WHERE outbox_id = ? "
            "AND outcome = 'snoozed' AND resolved_at >= ?",
            (outbox_id, to_utc_iso(clock.now() - ACTED_LATER_WITHIN)),
        )

    def _read(self, member_id: int) -> float | None:
        if self.read is None:
            return None
        try:
            return self.read(member_id)
        except Exception:
            log.warning("No energy read for member %s", member_id, exc_info=True)
            return None

    def observe(self, member: Member, event: InboundEvent) -> Outcome | None:
        """An inbound event resolves the open message it answers (or the latest one)."""
        now = to_utc_iso(clock.now())
        target_message = None
        if event.kind == "button" and event.button is not None:
            target_message = event.button.message_id
        elif event.kind == "reaction" and event.reaction is not None:
            target_message = event.reaction.message_id
        row = None
        if target_message is not None:
            row = self.db.one(
                "SELECT * FROM prompt_outcomes WHERE member_id = ? AND outcome IS NULL "
                "AND telegram_message_id = ? AND respond_by > ?",
                (member.id, target_message, now),
            )
        if row is None:
            row = self.db.one(
                "SELECT * FROM prompt_outcomes WHERE member_id = ? AND outcome IS NULL "
                "AND unseen = 0 AND respond_by > ? ORDER BY sent_at DESC LIMIT 1",
                (member.id, now),
            )
        if row is None:
            return None
        outcome: Outcome = "snoozed" if _is_snooze(event) else "acted"
        if event.kind == "button" and event.button is not None:  # EM8a: which one
            self.db.execute(
                "UPDATE prompt_outcomes SET tapped = ? WHERE id = ?",
                (event.button.label[:40], row["id"]),
            )
        self._resolve(row, outcome)
        return outcome

    def expire(self) -> int:
        """Messages nobody responded to in time count as ignored."""
        rows = self.db.query(
            "SELECT * FROM prompt_outcomes WHERE outcome IS NULL AND unseen = 0 "
            "AND respond_by <= ?",
            (to_utc_iso(clock.now()),),
        )
        for row in rows:
            self._resolve(row, "ignored")
        return len(rows)

    # ----- learning -----------------------------------------------------------

    def _resolve(self, row: dict[str, Any], outcome: Outcome) -> None:
        self.db.execute(
            "UPDATE prompt_outcomes SET outcome = ?, resolved_at = ? WHERE id = ?",
            (outcome, to_utc_iso(clock.now()), row["id"]),
        )
        if in_state(self.db, row["member_id"], datetime.fromisoformat(row["sent_at"])):
            return  # EM2a: a state is a stretch of days, not a time of day
        weight = self.kinds.step(row["kind"])  # EM2b: only kinds that test energy teach it
        if weight > 0:
            self.learn(row["member_id"], row["hour_of_week"], outcome, weight)
            if row.get("capacity") is not None:  # EM6: what the read missed, for modifiers
                residual = TARGETS[outcome] - row["capacity"]
                sent = datetime.fromisoformat(row["sent_at"])
                for listener in self.residual_listeners:
                    listener(row["member_id"], sent, residual)

    def learn(self, member_id: int, hour: int, outcome: Outcome, weight: float = 1.0) -> float:
        """Move that hour's baseline toward the outcome's target, by `weight` of a full step
        (EM2b: half for kinds that only partly test energy). Returns the new mean."""
        cell = self.db.one(
            "SELECT mean, n FROM energy_baseline WHERE member_id = ? AND hour_of_week = ?",
            (member_id, hour),
        )
        mean, n = (cell["mean"], cell["n"]) if cell else (prior(hour), 0)
        rate = max(LEARNING_FLOOR, 1 / (n + 1)) * weight
        new_mean = mean + rate * (TARGETS[outcome] - mean)
        self.db.execute(
            "INSERT INTO energy_baseline (member_id, hour_of_week, mean, n, updated_at) "
            "VALUES (?, ?, ?, ?, ?) ON CONFLICT(member_id, hour_of_week) DO UPDATE SET "
            "mean = excluded.mean, n = excluded.n, updated_at = excluded.updated_at",
            (member_id, hour, new_mean, n + 1, to_utc_iso(clock.now())),
        )
        return new_mean

    def history(self, member_id: int) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT kind, sent_at, outcome FROM prompt_outcomes WHERE member_id = ? ORDER BY id",
            (member_id,),
        )

    def recent(self, member_id: int, days: int = 14) -> list[Outcome]:
        """Resolved outcomes of proactive messages sent in the last `days` days."""
        since = to_utc_iso(clock.now() - timedelta(days=days))
        rows = self.db.query(
            "SELECT outcome FROM prompt_outcomes WHERE member_id = ? AND outcome IS NOT NULL "
            "AND sent_at >= ?",
            (member_id, since),
        )
        return [r["outcome"] for r in rows]

    def recent_rate(self, member_id: int, days: int = 14) -> float | None:
        """Share of recent proactive messages acted on (None if there aren't any)."""
        outcomes = self.recent(member_id, days)
        if not outcomes:
            return None
        return outcomes.count("acted") / len(outcomes)

    def outcome_of(self, outbox_id: int) -> Outcome | None:
        """How a particular sent message turned out (None: unsent or still open)."""
        return self.db.scalar(
            "SELECT outcome FROM prompt_outcomes WHERE outbox_id = ?", (outbox_id,)
        )


def _is_snooze(event: InboundEvent) -> bool:
    if event.kind == "button" and event.button is not None:
        decision = str(event.button.payload.get("decision", ""))
        return decision == "snooze" or event.button.label.lower() in SNOOZE_WORDS
    if event.kind == "reaction" and event.reaction is not None:
        return bool(set(event.reaction.added) & SNOOZE_REACTIONS)
    return event.text.strip().lower().rstrip("!. ") in SNOOZE_WORDS
