"""What's kept about an email as it's dealt with (AR8a): how it was sorted, its parcels, its
amount, its receipt. `MailHub` stores the email; everything else that changes one does it here.

Only the database is needed, so a feature can make one whether mail is on or not."""

from __future__ import annotations

from themi import clock
from themi.localtime import to_utc_iso
from themi.storage.db import Database


class Emails:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ----- sorting (triage) -----------------------------------------------------------

    def triaged(self, email_id: int, category: str, urgent_kind: str | None, summary: str) -> None:
        self.db.execute(
            "UPDATE emails SET triage_status = 'done', category = ?, urgent_kind = ?, summary = ?, "
            "triaged_at = ?, triage_attempts = triage_attempts + 1 WHERE id = ?",
            (category, urgent_kind, summary, to_utc_iso(clock.now()), email_id),
        )

    def triage_missed(self, email_id: int) -> None:
        """The model said nothing about it: it's still to sort, one try fewer."""
        self.db.execute(
            "UPDATE emails SET triage_attempts = triage_attempts + 1 WHERE id = ?", (email_id,)
        )

    def count_as(self, email_id: int, category: str | None) -> None:
        """Somebody said what it is ("urgent", "routine"), or took that back."""
        self.db.execute("UPDATE emails SET category = ? WHERE id = ?", (category, email_id))

    def not_noise(self, email_id: int) -> None:
        self.db.execute(
            "UPDATE emails SET category = 'routine' WHERE id = ? AND category = 'noise'",
            (email_id,),
        )

    # ----- what's in it ---------------------------------------------------------------

    def set_tracking(self, email_id: int, tracking: str | None) -> None:
        """The parcels' numbers in it, as `tracking.as_json` writes them."""
        self.db.execute("UPDATE emails SET tracking = ? WHERE id = ?", (tracking, email_id))

    def any_amount(self) -> bool:
        sql = "SELECT 1 FROM emails WHERE amount_cents IS NOT NULL LIMIT 1"
        return bool(self.db.scalar(sql))

    def set_amount(
        self, email_id: int, cents: int | None, currency: str | None, original: str | None
    ) -> None:
        """What was paid, in the household's currency; `currency` and `original` when it was in
        another."""
        self.db.execute(
            "UPDATE emails SET amount_cents = ?, currency = ?, amount_original = ? WHERE id = ?",
            (cents, currency, original, email_id),
        )

    def no_amount(self, email_id: int) -> None:
        """None could be read from it after all."""
        self.db.execute(
            "UPDATE emails SET amount_cents = NULL, currency = NULL WHERE id = ?", (email_id,)
        )

    def receipt_missed(self, email_id: int) -> None:
        """The model couldn't be asked: it's still to read, one try fewer."""
        self.db.execute(
            "UPDATE emails SET receipt_attempts = receipt_attempts + 1 WHERE id = ?", (email_id,)
        )

    def receipt_read(self, email_id: int) -> None:
        self.db.execute(
            "UPDATE emails SET receipt_parsed_at = ?, receipt_attempts = receipt_attempts + 1 "
            "WHERE id = ?",
            (to_utc_iso(clock.now()), email_id),
        )

    # ----- naming one elsewhere ---------------------------------------------------------

    def reference(self, email_id: int) -> str:
        """What a feature keeps to find the email again (`MailHub.link_to`), where the row's
        number won't do: an expense's source goes with it to another household, where that
        number is some other email. Empty when it's gone."""
        return str(self.db.scalar("SELECT service_id FROM emails WHERE id = ?", (email_id,)) or "")
