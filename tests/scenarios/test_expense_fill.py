"""EX2a: expense sheets filled in from receipts, calendars and the chat around a spend. The
clock starts Wednesday 21 October 2026, 9 am; Erin's Gmail is linked and watched."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from tests.fakes.gmail_api import FakeGmail
from tests.scenarios.harness import Scenario
from tests.scenarios.test_expense_sheets import add, expenses, value
from tests.scenarios.test_spending import inbox
from tests.scenarios.test_triage import arrive, verdict
from themi import clock
from themi.localtime import to_utc_iso
from themi.storage.migrations import split_statements

__all__ = ["inbox"]

MERIT = {
    "sender": "Merit <receipts@meritsf.com>",
    "subject": "Your receipt from Merit",
    "text": "Merit\nBurrata $14.00\nSteak frites $58.00\nTip $12.20\nTotal $84.20",
}


async def receipt(
    scenario: Scenario, fake: FakeGmail, mail: dict, total: int, kind: str = "takeout"
) -> int:
    (email,) = await arrive(scenario, fake, mail)
    scenario.primary.queue_structured({"results": [verdict(email, "receipt", mail["subject"])]})
    scenario.primary.queue_structured(
        {"kind": kind, "vendor": "Merit", "total_cents": total, "items": []}
    )
    await scenario.run_periodic("email.triage")
    return email


async def test_a_lunch_said_in_chat_then_its_receipt_fills_the_amount_quietly(
    scenario: Scenario, inbox: FakeGmail
) -> None:
    erin = scenario.member("Erin")
    await add(
        scenario, "Erin", "Lunch at Merit with Henderson, for work", "business",
        [value("vendor", "Merit"), value("business purpose", "Henderson lunch")],
    )  # fmt: skip
    (entry,) = expenses(scenario).entries([expenses(scenario).business_sheet(erin).id])
    assert entry.get("amount") is None

    before = len(scenario.inbox("Erin"))
    email = await receipt(scenario, inbox, MERIT, 8420)
    entry = expenses(scenario).entry(entry.id)
    amount = entry.values["amount"]
    assert (amount.value, amount.status, amount.confidence, amount.source_type) == (
        8420,
        "unverified",
        0.95,
        "email_receipt",
    )
    assert amount.evidence == "Total $84.20"  # the line, quoted
    assert amount.source_ref == scenario.app.db.scalar(
        "SELECT service_id FROM emails WHERE id = ?", (email,)
    )
    assert entry.values["vendor"].source_type == "direct_user_input"  # what she said stays
    assert entry.email_id == email
    assert scenario.inbox("Erin")[before:] == []  # quietly
    assert expenses(scenario).entries([expenses(scenario).takeout_sheet().id]) == []  # not twice


async def test_a_receipt_for_a_meal_never_mentioned(scenario: Scenario, inbox: FakeGmail) -> None:
    email = await receipt(scenario, inbox, MERIT, 8420)
    (entry,) = expenses(scenario).entries([expenses(scenario).takeout_sheet().id])
    assert (entry.origin, entry.email_id, entry.get("amount"), entry.get("vendor")) == (
        "email",
        email,
        8420,
        "Merit",
    )
    assert {v.status for v in entry.values.values()} == {"unverified"}
    assert entry.values["vendor"].evidence == "Merit"


async def test_a_total_the_receipt_doesnt_say_isnt_kept(
    scenario: Scenario, inbox: FakeGmail
) -> None:
    await receipt(scenario, inbox, MERIT, 9999)  # the model's number, written nowhere
    (entry,) = expenses(scenario).entries([expenses(scenario).takeout_sheet().id])
    assert entry.get("amount") is None and entry.get("vendor") == "Merit"


def calendar_lunch(scenario: Scenario, title: str, location: str) -> None:
    db = scenario.app.db
    account = db.scalar("SELECT id FROM linked_accounts ORDER BY id LIMIT 1")
    start = clock.now() + timedelta(hours=3)
    db.execute(
        "INSERT INTO calendar_entries (member_id, account_id, calendar_id, event_id, title, "
        "location, starts_at, ends_at, fetched_at) VALUES (?, ?, 'erin@example.com', 'ev1', ?, "
        "?, ?, ?, ?)",
        (scenario.member("Erin").id, account, title, location, to_utc_iso(start),
         to_utc_iso(start + timedelta(hours=1)), to_utc_iso(clock.now())),
    )  # fmt: skip


async def test_a_calendar_lunch_fills_the_place_and_why(
    scenario: Scenario, inbox: FakeGmail
) -> None:
    calendar_lunch(scenario, "Lunch with Henderson", "Merit, 123 Valencia St")
    await add(scenario, "Erin", "$84 business lunch", "business", [value("amount", "84")])
    await scenario.run_periodic("expenses.fill")
    (entry,) = expenses(scenario).entries(
        [expenses(scenario).business_sheet(scenario.member("Erin")).id]
    )
    vendor, purpose = entry.values["vendor"], entry.values["purpose"]
    assert (vendor.value, vendor.confidence, vendor.source_type, vendor.source_ref) == (
        "Merit",
        0.6,
        "calendar_event",
        "erin@example.com|ev1",
    )
    assert purpose.value == "Lunch with Henderson" and purpose.status == "unverified"
    assert entry.values["amount"].status == "verified"  # hers, untouched


async def test_an_event_alone_never_makes_an_entry(scenario: Scenario, inbox: FakeGmail) -> None:
    calendar_lunch(scenario, "Dinner at Nopa", "")
    await scenario.run_periodic("expenses.fill")
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM expense_entries") == 0


async def test_the_chat_around_a_spend_fills_what_it_says(scenario: Scenario) -> None:
    scenario.primary.queue_text("Sounds lovely.")
    await scenario.say("Erin", "Had lunch with Henderson at Merit today")
    await add(scenario, "Erin", "$84 for that lunch, for work", "business", [value("amount", "84")])
    await scenario.run_periodic("expenses.fill")
    from_chat = "SELECT COUNT(*) FROM expense_values WHERE source_type = 'chat_context'"
    assert scenario.app.db.scalar(from_chat) == 0

    clock.advance(timedelta(minutes=6))  # once the conversation's had time to go on
    scenario.primary.queue_structured(
        {"values": [
            {"field": "vendor", "value": "Merit", "quote": "at Merit"},
            {"field": "attendees", "value": "Henderson", "quote": "lunch with Henderson"},
            {"field": "note", "value": "the steak was great", "quote": "the steak was great"},
            {"field": "purpose", "value": "client pitch", "quote": "for work"},
        ]}
    )  # fmt: skip
    await scenario.run_periodic("expenses.fill")
    erin = scenario.member("Erin")
    (entry,) = expenses(scenario).entries([expenses(scenario).business_sheet(erin).id])
    assert entry.get("vendor") == "Merit" and entry.get("attendees") == "Henderson"
    assert entry.values["vendor"].source_type == "chat_context"
    assert entry.values["vendor"].confidence == 0.7
    assert entry.values["vendor"].source_ref.startswith("message:")
    assert entry.get("note") is None  # never said: dropped
    assert entry.get("purpose") is None  # "client pitch" isn't in "for work"
    prompt = scenario.primary.requests[-1].prompt
    assert '<data source="the chat">' in prompt

    await scenario.run_periodic("expenses.fill")  # read once
    assert len([r for r in scenario.primary.requests if r.schema and "the chat" in r.prompt]) == 1


# ----- F83a: one order is one spend ------------------------------------------------------

DOORDASH = "DoorDash <no-reply@doordash.com>"
CONFIRMED = {
    "sender": DOORDASH,
    "subject": "Order Confirmation for Michael from Chipotle Mexican Grill",
    "text": "Thanks for your order\nPaid with Apple Pay Chipotle Mexican Grill Total: $53.36",
}
DROPPED = {
    "sender": DOORDASH,
    "subject": "Details of your no-contact delivery from Chipotle Mexican Grill",
    "text": "Your no-contact order was dropped off. Your Dasher dropped off your order.",
}


async def order_mail(
    scenario: Scenario, fake: FakeGmail, mail: dict, total: int, vendor: str
) -> int:
    (email,) = await arrive(scenario, fake, mail)
    scenario.primary.queue_structured({"results": [verdict(email, "receipt", mail["subject"])]})
    scenario.primary.queue_structured(
        {"kind": "takeout", "vendor": vendor, "total_cents": total, "items": []}
    )
    await scenario.run_periodic("email.triage")
    return email


def takeout(scenario: Scenario) -> list[tuple[str, int | None]]:
    e = expenses(scenario)
    return [(x.get("vendor"), x.get("amount")) for x in e.entries([e.takeout_sheet().id])]


CHIPOTLE = "Chipotle Mexican Grill"


async def test_bug_334_an_orders_second_email_is_the_same_spend(
    scenario: Scenario, inbox: FakeGmail
) -> None:
    first = await order_mail(scenario, inbox, CONFIRMED, 5336, CHIPOTLE)
    await scenario.advance(minutes=32)
    await order_mail(scenario, inbox, DROPPED, 0, CHIPOTLE)
    assert takeout(scenario) == [(CHIPOTLE, 5336)]
    assert expenses(scenario).entry(1).email_id == first
    await scenario.advance(hours=26)
    await scenario.run_periodic("expenses.ask")
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM expense_asks") == 0  # nothing to ask


async def test_f83a_the_delivery_email_first(scenario: Scenario, inbox: FakeGmail) -> None:
    await order_mail(scenario, inbox, DROPPED, 0, CHIPOTLE)
    assert takeout(scenario) == [(CHIPOTLE, None)]
    await scenario.advance(minutes=10)
    await order_mail(scenario, inbox, CONFIRMED, 5336, CHIPOTLE)
    assert takeout(scenario) == [(CHIPOTLE, 5336)]
    amount = expenses(scenario).entry(1).values["amount"]
    assert amount.evidence.endswith("Total: $53.36")


async def test_f83a_two_orders_from_one_place_stay_two(
    scenario: Scenario, inbox: FakeGmail
) -> None:
    await order_mail(scenario, inbox, CONFIRMED, 5336, CHIPOTLE)
    await scenario.advance(hours=3)
    again = {**CONFIRMED, "text": CONFIRMED["text"].replace("53.36", "12.00")}
    await order_mail(scenario, inbox, again, 1200, CHIPOTLE)
    assert takeout(scenario) == [(CHIPOTLE, 5336), (CHIPOTLE, 1200)]


async def test_f83a_a_meal_said_in_looser_words_takes_its_receipt(
    scenario: Scenario, inbox: FakeGmail
) -> None:
    await add(
        scenario, "Erin", "$81.51 on Ethiopian food", "takeout",
        [value("vendor", "Ethiopian food"), value("amount", "81.51")],
    )  # fmt: skip
    zeni = {
        "sender": "Zeni <orders@zeni.com>",
        "subject": "Your order from Zeni Ethiopian",
        "text": "Zeni Ethiopian\nTotal $81.51",
    }
    await order_mail(scenario, inbox, zeni, 8151, "Zeni Ethiopian")
    assert takeout(scenario) == [("Zeni Ethiopian", 8151)]
    other = {
        "sender": "Nopa <orders@nopa.com>", "subject": "Your order from Nopa",
        "text": "Nopa\nTotal $81.51",
    }  # fmt: skip
    await order_mail(scenario, inbox, other, 8151, "Nopa")  # the same total, another place
    assert takeout(scenario) == [("Zeni Ethiopian", 8151), ("Nopa", 8151)]


async def test_f83a_the_doubles_already_kept_go(scenario: Scenario, inbox: FakeGmail) -> None:
    from themi_home.expenses import Value
    from themi_home.spending import SpendingModule

    e, erin, db = expenses(scenario), scenario.member("Erin"), scenario.app.db
    sheet = e.takeout_sheet()

    def entry(vendor: str, cents: int, origin: str = "email", email: int | None = None) -> int:
        values = {
            "amount": Value.said(cents),
            "date": Value.said("2026-10-31"),
            "vendor": Value.said(vendor),
        }
        return e.add(sheet, erin, values, origin=origin, email_id=email).id  # type: ignore[arg-type]

    first = (await arrive(scenario, inbox, CONFIRMED))[0]
    await scenario.advance(minutes=32)
    second = (await arrive(scenario, inbox, DROPPED))[0]
    zeni = (await arrive(scenario, inbox, {**MERIT, "subject": "Zeni"}))[0]
    kept = entry(CHIPOTLE, 5336, email=first)
    entry(CHIPOTLE, 5336, email=second)  # the amount typed when Themi asked
    entry("Ethiopian food", 8151, origin="chat")
    read = entry("Zeni Ethiopian", 8151, email=zeni)
    other = entry("Nopa", 8151, origin="chat")
    assert SpendingModule.migrations is not None
    schema = Path(SpendingModule.migrations) / "0005_one_order_one_spend.sql"
    for statement in split_statements(schema.read_text()):
        db.execute(statement)
    assert [x.id for x in e.entries([sheet.id])] == [kept, read, other]
