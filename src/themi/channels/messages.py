"""What's been sent to people, and what still waits, as other features ask about it (AR6a).

The `outbox` table is the outbox's own. A feature that needs to know whether its message has
gone, when the last one like it went, or which of its messages someone answered asks here:
`Outbox` is one of these, and `Messages(db)` is enough where there's only a database.

A message is found by what it's `about`: the beginning of its dedupe key, which its feature
made ("task-12-", "email-urgent:").
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Any, Literal, TypedDict, Unpack

from themi.accounts import Member
from themi.localtime import to_utc_iso
from themi.storage.db import Database

Row = dict[str, Any]


class Which(TypedDict, total=False):
    """Which messages are meant; what isn't said doesn't matter."""

    member_id: int
    kind: str
    about: str  # what the dedupe key starts with
    key: str  # the whole of it
    status: Literal["queued", "sent", "failed"]
    message_id: int  # the channel's own number for it
    reply_id: int  # the model's reply it was part of
    sent_since: datetime
    due_since: datetime
    written_since: datetime


_WHERE = {
    "member_id": "member_id = ?",
    "kind": "kind = ?",
    "about": r"dedupe_key LIKE ? ESCAPE '\'",
    "key": "dedupe_key = ?",
    "status": "status = ?",
    "message_id": "telegram_message_id = ?",
    "reply_id": "reply_id = ?",
    "sent_since": "sent_at >= ?",
    "due_since": "send_after >= ?",
    "written_since": "created_at >= ?",
}


def _like(start: str) -> str:
    for special in "\\%_":
        start = start.replace(special, "\\" + special)
    return start + "%"


def _where(which: Which) -> tuple[str, list[Any]]:
    values: list[Any] = []
    for name, value in which.items():
        if isinstance(value, datetime):
            value = to_utc_iso(value)
        values.append(_like(str(value)) if name == "about" else value)
    return " AND ".join(_WHERE[name] for name in which) or "1", values


class Messages:
    """Questions about the outbox's rows, and the few changes to one that's another
    feature's to make."""

    def __init__(self, db: Database) -> None:
        self.db = db

    # ----- several ------------------------------------------------------------

    def find(self, **which: Unpack[Which]) -> list[Row]:
        """The messages that fit, in the order they were written."""
        where, values = _where(which)
        return self.db.query(f"SELECT * FROM outbox WHERE {where} ORDER BY id", values)

    def count(self, **which: Unpack[Which]) -> int:
        where, values = _where(which)
        return int(self.db.scalar(f"SELECT COUNT(*) FROM outbox WHERE {where}", values) or 0)

    def last(self, *, by: Literal["id", "sent_at"] = "id", **which: Unpack[Which]) -> Row | None:
        """The last one written (or, `by="sent_at"`, the last one sent)."""
        where, values = _where(which)
        return self.db.one(f"SELECT * FROM outbox WHERE {where} ORDER BY {by} DESC LIMIT 1", values)

    def waiting(self, about: str, member: Member | None = None) -> list[Row]:
        """Those about this still to go (to this person)."""
        if member is None:
            return self.find(about=about, status="queued")
        return self.find(about=about, status="queued", member_id=member.id)

    def asked_at(self, about: str) -> datetime | None:
        """When the first message about this went, if one has."""
        sent = [row["sent_at"] for row in self.find(about=about, status="sent")]
        return datetime.fromisoformat(min(sent)) if sent else None

    def queued(self, member_id: int) -> list[Row]:
        """All that's still to go to someone, the soonest first."""
        return self.db.query(
            "SELECT * FROM outbox WHERE member_id = ? AND status = 'queued' ORDER BY send_after",
            (member_id,),
        )

    # ----- one, by its id -----------------------------------------------------

    def status(self, outbox_id: int | None) -> str | None:
        """ "queued", "sent" or "failed"; None for one that was taken back, or never was."""
        if outbox_id is None:
            return None
        return self.db.scalar("SELECT status FROM outbox WHERE id = ?", (outbox_id,))

    def is_waiting(self, outbox_id: int | None) -> bool:
        return self.status(outbox_id) == "queued"

    def sent_at(self, outbox_id: int | None) -> datetime | None:
        """When it went; None for one that hasn't."""
        at = self.db.scalar(
            "SELECT sent_at FROM outbox WHERE id = ? AND status = 'sent'", (outbox_id,)
        )
        return datetime.fromisoformat(at) if at else None

    def message_id(self, outbox_id: int) -> int | None:
        """The Telegram message id of a sent outbox message (None if not sent yet)."""
        row = self.db.one(
            "SELECT telegram_message_id FROM outbox WHERE id = ? AND status = 'sent'",
            (outbox_id,),
        )
        return row["telegram_message_id"] if row else None

    def shown_as(self, outbox_ids: Iterable[int | None]) -> tuple[int, ...]:
        """The channel's own numbers for those of these that have gone, in their order."""
        found = (self.message_id(i) for i in outbox_ids if i is not None)
        return tuple(number for number in found if number is not None)

    # ----- a conversation -----------------------------------------------------

    def last_started(self, member_id: int, by: datetime) -> Row | None:
        """The last message Themi started with someone (not a reply, not an alert)."""
        return self.db.one(
            "SELECT * FROM outbox WHERE member_id = ? AND status = 'sent' "
            "AND priority IN ('normal', 'low') AND sent_at <= ? ORDER BY sent_at DESC LIMIT 1",
            (member_id, to_utc_iso(by)),
        )

    def newest(self) -> int:
        """The newest message's id, to ask later what came after it (`replied_since`)."""
        return int(self.db.scalar("SELECT COALESCE(MAX(id), 0) FROM outbox"))

    def replied_since(self, member_id: int, newest: int, *, besides: str) -> bool:
        """Whether a reply was written to them after that one, other than a `besides`."""
        return bool(
            self.db.one(
                "SELECT 1 FROM outbox WHERE id > ? AND member_id = ? AND priority = 'reply' "
                "AND kind != ?",
                (newest, member_id, besides),
            )
        )

    # ----- changes ------------------------------------------------------------

    def cancel(self, outbox_id: int) -> bool:
        """Withdraw a message that hasn't gone out yet. False if it already went."""
        return bool(
            self.db.update("DELETE FROM outbox WHERE id = ? AND status = 'queued'", (outbox_id,))
        )

    def withdraw(self, about: str, member: Member | None = None) -> bool:
        """Withdraw those about this that haven't gone (to this person). True if any was."""
        return any([self.cancel(row["id"]) for row in self.waiting(about, member)])

    def reword(self, outbox_id: int, text: str) -> None:
        """Another text for a message that hasn't gone out yet."""
        self.db.execute(
            "UPDATE outbox SET text = ? WHERE id = ? AND status = 'queued'", (text, outbox_id)
        )

    def ended(self, outbox_id: int, outcome: str, *, again: bool = True) -> None:
        """How the card in this message ended, for `themi feedback` (F38c). With `again`
        False, a card that has an outcome keeps it."""
        outcome_is = "?" if again else "COALESCE(card_outcome, ?)"
        self.db.execute(
            f"UPDATE outbox SET card_outcome = {outcome_is} WHERE id = ?", (outcome, outbox_id)
        )
