"""AR8: the features that keep a table, asked to change it by the others."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from tests.fixtures.family import SeededFamily
from themi import clock
from themi.accounts import SYSTEM, InvalidValue, forget_devices
from themi.calendars import Draft
from themi.calendars.entries import KeptEntries
from themi.calendars.followed import FollowedEvents
from themi.mail.emails import Emails
from themi.standard.habits import KeptHabits
from themi.standard.lists import Lists
from themi.standard.timing import label_wrong, mark_wrong, unmark_wrong
from themi.storage.db import Database
from themi.storage.meta import remember, remembered
from themi_google.senders import suggested
from themi_home.connectors.device_log import DeviceLog
from themi_home.groceries import MirroredGroceries

AT = datetime(2026, 12, 15, 18, 0, tzinfo=UTC)


def account(family: SeededFamily, member_id: int, address: str) -> int:
    return family.store.db.execute(
        "INSERT INTO linked_accounts (member_id, provider, address, refresh_token, created_at) "
        "VALUES (?, 'google', ?, x'00', ?)",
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
        "INSERT INTO emails (account_id, service_id, thread_id, from_address, subject, "
        "received_at, created_at) VALUES (?, 'g1', 't1', 'x@example.com', 'Hi', ?, ?)",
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


class FakeCalendar:
    """The household's calendar, which only remembers. It's its own hub."""

    def __init__(self, account_id: int) -> None:
        self.account_id = account_id
        self.hub = self
        self.asked = 0
        self.written: list[tuple[str, str, str]] = []
        self.deleted: list[str] = []
        self.followers: list[Any] = []

    async def target(self) -> Any:
        self.asked += 1
        return SimpleNamespace(account=SimpleNamespace(id=self.account_id), calendar_id="family")

    def key_of(self, kept: str) -> str:
        return kept.removeprefix("kept-")

    async def write(
        self, what_for: str, key: str, account_id: int, calendar_id: str, event: Draft
    ) -> str:
        self.written.append((what_for, key, event.title))
        return f"kept-{key}"

    async def remove(self, account_id: int, calendar_id: str, event: str) -> None:
        self.deleted.append(event)


async def test_an_event_that_follows_something(family: SeededFamily, db: Database) -> None:
    calendar = FakeCalendar(account(family, family.husband.id, "someone@example.com"))
    tasks = FollowedEvents(family.store, calendar, "task")  # type: ignore[arg-type]
    items = FollowedEvents(family.store, calendar, "maintenance")  # type: ignore[arg-type]
    day = date(2026, 10, 27)
    assert tasks.get(7) is None
    tasks.follow(7)
    tasks.follow(7)  # approved twice: one event
    row = tasks.get(7)
    assert row is not None and items.get(7) is None  # a task's isn't an item's
    key = row["event_id"]
    await tasks.write(row, Draft("One", day, day + timedelta(days=1)))
    row = tasks.get(7)
    assert row is not None and row["state"] == "synced" and row["calendar_id"] == "family"
    assert row["event_id"] == f"kept-{key}"  # the id its service gave it
    await tasks.write(row, Draft("Two", day, day + timedelta(days=1)))
    assert calendar.asked == 1  # it stays on the calendar it's on
    assert calendar.written == [("task:7", key, "One"), ("task:7", key, "Two")]
    await tasks.remove(row)
    row = tasks.get(7)
    assert row is not None and row["state"] == "deleted"
    await tasks.remove(row)
    assert calendar.deleted == [row["event_id"]]  # gone once


# ----- AR8b: lists, routines and groceries ------------------------------------------------


def test_a_list_kept_the_same_on_the_wall(family: SeededFamily, db: Database) -> None:
    lists = Lists(SimpleNamespace(store=family.store))  # type: ignore[arg-type]

    def item(item_id: int) -> dict[str, Any]:
        row = db.one("SELECT * FROM list_items WHERE id = ?", (item_id,))
        assert row is not None
        return row

    made = lists.heard_list("Packing")
    lists.heard_list_name(made, "Packing list")
    shared = db.one("SELECT * FROM lists WHERE id = ?", (made,))
    assert shared is not None and (shared["name"], shared["owner_id"]) == ("Packing list", None)
    hats = lists.heard_item(made, "Hats", False)
    assert (item(hats)["done"], item(hats)["done_at"], item(hats)["pending"]) == (0, None, 0)
    lists.heard_change(hats, "Warm hats", True)
    ticked = item(hats)["done_at"]
    assert item(hats)["name"] == "Warm hats" and ticked
    clock.freeze(AT + timedelta(hours=1))
    lists.heard_change(hats, "Hats", True)
    assert item(hats)["done_at"] == ticked  # when it was ticked stays
    lists.heard_change(hats, "Hats", False)
    assert item(hats)["done_at"] is None
    db.execute("UPDATE list_items SET pending = 1")
    lists.sent(hats)
    assert not item(hats)["pending"]
    db.execute("UPDATE list_items SET pending = 1")
    lists.nothing_to_send(made)
    assert not item(hats)["pending"]
    lists.someday_asked(hats)
    assert item(hats)["someday_asked_at"]
    lists.heard_gone(hats)
    assert not db.query("SELECT * FROM list_items")


def test_groceries_kept_the_same_in_another_app(family: SeededFamily, db: Database) -> None:
    there = MirroredGroceries(db)

    def rows() -> dict[str, dict[str, Any]]:
        return {r["name"]: r for r in db.query("SELECT * FROM grocery_list")}

    there.heard("milk", "r1", "needed", AT, None)
    there.heard("eggs", "r2", "bought", AT, None)
    assert rows()["milk"]["done_at"] is None and rows()["eggs"]["done_at"]
    assert {r["mirror_state"] for r in rows().values()} == {"done"}
    there.forget_ids()  # another list there: what's needed goes onto it
    there.send_the_rest()
    assert (rows()["milk"]["remote_id"], rows()["milk"]["mirror_state"]) == (None, "pending")
    assert (rows()["eggs"]["remote_id"], rows()["eggs"]["mirror_state"]) == ("r2", "done")
    milk = rows()["milk"]["id"]
    there.not_sent(milk, 1, AT, "no answer")
    assert (rows()["milk"]["mirror_attempts"], rows()["milk"]["mirror_error"]) == (1, "no answer")
    there.is_there(milk, "r9")
    there.heard_gone("r9")  # changed here since: its change wins
    assert rows()["milk"]["status"] == "needed"
    there.sent(milk, "bought", None)  # it changed while it was being sent
    assert rows()["milk"]["mirror_state"] == "pending"
    there.sent(milk, "needed", None)
    assert (rows()["milk"]["mirror_state"], rows()["milk"]["remote_id"]) == ("done", "r9")
    there.heard_gone("r9")
    assert rows()["milk"]["status"] == "removed"
    there.heard_bought(milk)  # gone already
    assert rows()["milk"]["status"] == "removed"


# ----- AR8c: devices --------------------------------------------------------------------


def device(family: SeededFamily, provider: str, external_id: str = "d1") -> int:
    return family.store.add_device(SYSTEM, provider, external_id, "A device").id


def test_unlinking_takes_only_that_makers_devices(family: SeededFamily, db: Database) -> None:
    device(family, "tuya", "t1")
    device(family, "tuya", "t2")
    kept_one = device(family, "roborock", "r1")
    forget_devices(db, "tuya")
    assert [d.id for d in family.store.list_devices()] == [kept_one]
    with pytest.raises(InvalidValue):
        forget_devices(db, "Not a maker")  # IN2: the makers are an open list


def test_an_appliance_s_run(family: SeededFamily, db: Database) -> None:
    log, washer, dryer = (
        DeviceLog(db),
        device(family, "lg_thinq", "w"),
        device(family, "lg_thinq", "d"),
    )
    log.ended(washer, AT)  # none going: nothing to end
    log.ends_in(washer, AT, 5)
    assert not db.query("SELECT * FROM appliance_cycles")
    log.started(washer, AT)
    log.started(dryer, AT)
    assert log.running(washer) and log.end_unknown(washer)
    log.ends_in(washer, AT, 50)
    log.ends_in(washer, AT, 40)  # the latest read wins
    assert not log.end_unknown(washer) and log.end_unknown(dryer)
    log.ended(washer, AT + timedelta(minutes=41))
    assert not log.running(washer) and log.running(dryer)
    row = db.one("SELECT * FROM appliance_cycles WHERE device_id = ?", (washer,))
    assert row is not None
    assert datetime.fromisoformat(row["ends_at"]) == AT + timedelta(minutes=40)
    assert datetime.fromisoformat(row["ended_at"]) == AT + timedelta(minutes=41)


def test_what_a_device_said_last(family: SeededFamily, db: Database) -> None:
    log, vacuum = DeviceLog(db), device(family, "roborock")
    log.said(vacuum, "cleaning", AT)
    log.said(vacuum, "docked", AT + timedelta(minutes=5))
    (row,) = db.query("SELECT * FROM device_states")
    assert row["state"] == "docked"
    assert datetime.fromisoformat(row["seen_at"]) == AT + timedelta(minutes=5)


# ----- AR8d: accounts, check-ins and the rest -------------------------------------------


def test_how_the_sync_with_an_account_goes(family: SeededFamily, db: Database) -> None:
    store, inbox = family.store, account(family, family.husband.id, "someone@example.com")

    def row() -> dict[str, Any]:
        found = db.one(
            "SELECT * FROM linked_accounts a JOIN account_uses u ON u.account_id = a.id "
            "WHERE a.id = ? AND u.use = 'mail'",
            (inbox,),
        )
        assert found is not None
        return found

    store.set_account_uses(inbox, ["mail", "calendar"])
    later = AT + timedelta(minutes=10)
    store.account_sync_failed(inbox, later)
    store.account_sync_failed(inbox, later)
    assert row()["poll_failures"] == 2 and datetime.fromisoformat(row()["poll_after"]) == later
    assert row()["last_synced_at"] is None
    assert store.account_reading(inbox, "calendar").failures == 0  # IN2: each use apart
    store.account_synced(inbox, later)
    assert row()["poll_failures"] == 0 and datetime.fromisoformat(row()["last_synced_at"]) == AT
    store.account_synced_to(inbox, "h42")
    store.account_tabs_learned(inbox, {"social": True, "forums": False})
    assert row()["place"] == "h42" and row()["tabs_checked_at"]
    assert json.loads(row()["tabs"]) == {"social": True, "forums": False}
    store.account_loss_told(inbox)
    assert row()["alerted_at"]
    store.set_linked_account_enabled(inbox, True)  # linked again
    assert row()["alerted_at"] is None and row()["poll_after"] is None
    store.set_account_uses(inbox, ["mail"])  # linked again, with the calendar unticked
    assert store.get_linked_account(inbox).uses == {"mail": True}
    assert store.account_reading(inbox).place == "h42"


def test_what_a_member_and_the_family_chose(family: SeededFamily, db: Database) -> None:
    store, me, other = family.store, family.husband.id, family.erin.id
    untouched = db.one("SELECT * FROM members WHERE id = ?", (other,))
    store.set_image_cap(me, 3)
    store.set_picture_cap(me, 7)
    store.set_calendar_labels(me, {"focus": "Heads down"})
    row = db.one("SELECT * FROM members WHERE id = ?", (me,))
    assert row is not None
    assert (row["image_daily_cap"], row["picture_daily_cap"]) == (3, 7)
    assert json.loads(row["calendar_labels"]) == {"focus": "Heads down"}
    store.set_calendar_labels(me, {})  # back to the usual ones
    assert db.scalar("SELECT calendar_labels FROM members WHERE id = ?", (me,)) is None
    assert db.one("SELECT * FROM members WHERE id = ?", (other,)) == untouched
    inbox = account(family, me, "someone@example.com")
    store.set_family_calendar(inbox, "Ours")
    row = db.one("SELECT * FROM family")
    assert row is not None
    assert (row["calendar_account_id"], row["calendar_name"]) == (inbox, "Ours")


def test_what_themi_remembers_about_itself(db: Database) -> None:
    assert remembered(db, "somewhere") is None
    remember(db, "somewhere", "1")
    remember(db, "somewhere", "2")
    assert remembered(db, "somewhere") == "2"


def test_a_habit_for_burnout_only(family: SeededFamily, db: Database) -> None:
    habits, me = KeptHabits(db), family.erin.id
    first = habits.new_for_burnout(me, "a glass of water", "")
    (row,) = db.query("SELECT * FROM habits")
    assert (row["status"], row["burnout"], row["prompt"]) == ("offered", "only", row["idea"])
    assert row["burnout_prompt"] is None
    habits.retire(first)
    again = habits.new_for_burnout(me, "a glass of water", "Water?")  # starts again, not twice
    assert again == first
    (row,) = db.query("SELECT * FROM habits")
    assert (row["status"], row["prompt"], row["burnout_prompt"]) == ("offered", "Water?", "Water?")
    habits.in_burnout(first, "held", "")
    (row,) = db.query("SELECT * FROM habits")
    assert (row["burnout"], row["burnout_prompt"]) == ("held", None)


def test_a_reply_marked_wrong(family: SeededFamily, db: Database) -> None:
    reply = db.execute(
        "INSERT INTO replies (member_id, started_at) VALUES (?, ?)",
        (family.erin.id, AT.isoformat()),
    )

    def row() -> dict[str, Any]:
        found = db.one("SELECT * FROM replies WHERE id = ?", (reply,))
        assert found is not None
        return found

    mark_wrong(db, reply)
    first = row()["marked_at"]
    clock.advance(timedelta(minutes=1))
    mark_wrong(db, reply)  # the first time is kept
    assert first and row()["marked_at"] == first
    unmark_wrong(db, reply)
    assert row()["marked_at"] is None
    mark_wrong(db, reply)
    label_wrong(db, reply, "model_choice", "add_task")
    assert (row()["label"], row()["right_tool"]) == ("model_choice", "add_task")
    unmark_wrong(db, reply)  # labelled: it stays
    assert row()["marked_at"] and row()["labelled_at"]
