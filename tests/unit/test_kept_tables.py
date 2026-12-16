"""AR8: the features that keep a table, asked to change it by the others."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from tests.fixtures.family import SeededFamily
from themi import clock
from themi.storage.db import Database
from themi_google.calendar import FollowedEvents
from themi_google.connectors.gcal.entries import KeptEntries
from themi_google.connectors.gmail.emails import Emails
from themi_google.senders import suggested

AT = datetime(2026, 12, 15, 18, 0, tzinfo=UTC)


def account(family: SeededFamily, member_id: int, address: str) -> int:
    return family.store.db.execute(
        "INSERT INTO linked_accounts (member_id, provider, address, refresh_token, created_at) "
        "VALUES (?, 'gmail', ?, x'00', ?)",
        (member_id, address, AT.isoformat()),
    )


# ----- AR8a: emails ---------------------------------------------------------------------


@pytest.fixture
def db(family: SeededFamily) -> Database:
    clock.freeze(AT)
    return family.store.db


@pytest.fixture
def email(family: SeededFamily, db: Database) -> int:
    inbox = account(family, family.husband.id, "someone@example.com")
    return db.execute(
        "INSERT INTO emails (account_id, gmail_id, thread_id, from_address, subject, received_at, "
        "created_at) VALUES (?, 'g1', 't1', 'x@example.com', 'Hi', ?, ?)",
        (inbox, AT.isoformat(), AT.isoformat()),
    )


def kept(db: Database, email_id: int) -> dict[str, Any]:
    row = db.one("SELECT * FROM emails WHERE id = ?", (email_id,))
    assert row is not None
    return row


def test_sorting_an_email(db: Database, email: int) -> None:
    emails = Emails(db)
    emails.triage_missed(email)
    row = kept(db, email)
    assert (row["triage_status"], row["triage_attempts"]) == ("pending", 1)
    emails.triaged(email, "noise", None, "A sale")
    row = kept(db, email)
    assert (row["triage_status"], row["category"], row["summary"]) == ("done", "noise", "A sale")
    assert row["triage_attempts"] == 2 and row["triaged_at"]
    emails.not_noise(email)
    assert kept(db, email)["category"] == "routine"
    emails.count_as(email, "urgent")
    emails.not_noise(email)  # urgent stays urgent
    assert kept(db, email)["category"] == "urgent"
    emails.count_as(email, None)  # an undo puts back what it was, unsorted too
    assert kept(db, email)["category"] is None


def test_what_is_in_an_email(db: Database, email: int) -> None:
    emails = Emails(db)
    emails.set_tracking(email, "[]")
    emails.set_amount(email, 1250, "EUR", "€11.50")
    row = kept(db, email)
    assert (row["tracking"], row["amount_cents"], row["currency"]) == ("[]", 1250, "EUR")
    assert row["amount_original"] == "€11.50"
    emails.no_amount(email)
    assert kept(db, email)["amount_cents"] is None
    emails.receipt_missed(email)
    row = kept(db, email)
    assert row["receipt_attempts"] == 1 and row["receipt_parsed_at"] is None
    emails.receipt_read(email)
    row = kept(db, email)
    assert row["receipt_attempts"] == 2 and row["receipt_parsed_at"]


def test_a_sender_offered_twice_keeps_its_offer(family: SeededFamily, db: Database) -> None:
    inbox = account(family, family.husband.id, "someone@example.com")
    first = suggested(db, inbox, "school@example.com", "School")
    assert suggested(db, inbox, "school@example.com", "The school") == first
    assert suggested(db, inbox, "vet@example.com", "Vet") != first


# ----- AR8a: the calendar ---------------------------------------------------------------


def test_a_change_to_an_event_shows_for_everyone_who_sees_it(
    family: SeededFamily, db: Database
) -> None:
    readers = [
        (m.id, account(family, m.id, f"{m.id}@example.com")) for m in family.store.list_members()
    ]
    entries, later = KeptEntries(db), AT + timedelta(hours=1)

    def add(title: str) -> None:
        entries.add(
            readers, "family", "e1", title, "", AT, later,
            all_day=False, busy=True, source="event:1",
        )  # fmt: skip

    add("Dentist")
    add("Dentist, again")  # in its place, not beside it
    rows = db.query("SELECT * FROM calendar_entries WHERE event_id = 'e1'")
    assert [(r["member_id"], r["title"]) for r in rows] == [
        (member_id, "Dentist, again") for member_id, _ in readers
    ]
    entries.change("e1", "Vet", "Main St", later, later + timedelta(hours=1), all_day=False)
    rows = db.query("SELECT * FROM calendar_entries WHERE event_id = 'e1'")
    assert {(r["title"], r["location"]) for r in rows} == {("Vet", "Main St")}
    entries.remove("e1")
    assert not db.query("SELECT * FROM calendar_entries WHERE event_id = 'e1'")


class FakeSync:
    """A family calendar that only remembers."""

    def __init__(self, account_id: int) -> None:
        self.account_id = account_id
        self.asked = 0
        self.written: list[tuple[int, str, str, dict[str, Any]]] = []
        self.deleted: list[str] = []

    async def target(self) -> Any:
        from types import SimpleNamespace

        self.asked += 1
        return SimpleNamespace(account=SimpleNamespace(id=self.account_id), calendar_id="family")

    async def upsert(self, account_id: int, calendar_id: str, event: str, body: Any) -> None:
        self.written.append((account_id, calendar_id, event, body))

    async def delete(self, account_id: int, calendar_id: str, event: str) -> None:
        self.deleted.append(event)


async def test_an_event_that_follows_something(family: SeededFamily, db: Database) -> None:
    sync = FakeSync(account(family, family.husband.id, "someone@example.com"))
    tasks = FollowedEvents(family.store, sync, "task")  # type: ignore[arg-type]
    items = FollowedEvents(family.store, sync, "maintenance")  # type: ignore[arg-type]
    assert tasks.get(7) is None
    tasks.follow(7)
    tasks.follow(7)  # approved twice: one event
    row = tasks.get(7)
    assert row is not None and items.get(7) is None  # a task's isn't an item's
    await tasks.write(row, {"summary": "One"})
    row = tasks.get(7)
    assert row is not None and row["state"] == "synced" and row["calendar_id"] == "family"
    await tasks.write(row, {"summary": "Two"})
    assert sync.asked == 1  # it stays on the calendar it's on
    assert [w[3]["summary"] for w in sync.written] == ["One", "Two"]
    await tasks.remove(row)
    row = tasks.get(7)
    assert row is not None and row["state"] == "deleted"
    await tasks.remove(row)
    assert sync.deleted == [row["event_id"]]  # gone once
