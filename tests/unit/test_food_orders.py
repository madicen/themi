"""FD1: the DoorDash rule and the delivery services' addresses."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from themi_google.deliveries import parse
from themi_google.food_orders import FoodOrder, from_email, safeway_when, service, window

FIXTURES = Path(__file__).parents[1] / "fixtures" / "food_emails"


def row(sender: str, subject: str) -> dict[str, str]:
    return {"from_address": sender, "subject": subject}


def test_a_delivery_services_address_names_it() -> None:
    assert service("no-reply@doordash.com") == "DoorDash"
    assert service("no-reply@messages.doordash.com") == "DoorDash"
    assert service("noreply@uber.com") == "Uber Eats"
    assert service("orders@instacart.com") == "Instacart"
    assert service("orders@chewy.com") == ""
    assert service("someone@notdoordash.com") == ""  # a lookalike isn't a subdomain
    assert service("") == ""


def test_doordashs_drop_off_is_a_delivered_food_order() -> None:
    subject = "Details of your no-contact delivery from Chipotle Mexican Grill"
    assert from_email(row("no-reply@doordash.com", subject)) == FoodOrder(
        "Chipotle Mexican Grill", "delivered", "DoorDash"
    )
    # FD4 checks this guess with a real hand-it-to-me order
    hand = from_email(row("no-reply@doordash.com", "Details of your delivery from Sweetgreen"))
    assert hand is not None and hand.shop == "Sweetgreen"


def test_only_doordash_itself_sends_a_drop_off() -> None:
    subject = "Details of your no-contact delivery from Chipotle Mexican Grill"
    assert from_email(row("phish@example.com", subject)) is None
    assert from_email(row("no-reply@doordash.com", "Re: " + subject)) is None


def test_of_a_month_of_doordash_mail_only_the_six_drop_offs_count() -> None:
    mail = json.loads((FIXTURES / "doordash_subjects.json").read_text())
    orders = [o for sender, subject in mail if (o := from_email(row(sender, subject)))]
    assert [o.shop for o in orders] == [
        "Sweetgreen",
        "Chipotle Mexican Grill",
        "Tane Vegan Izakaya",
        "Chipotle Mexican Grill",
        "Chipotle Mexican Grill",
        "Chipotle Mexican Grill",
    ]


def test_the_models_food_flag_is_kept_only_when_true() -> None:
    raw = {"shop": "Thai Place", "tracking": "", "date": "", "status": "delivered"}
    assert parse({**raw, "food": True})["food"] == "1"  # type: ignore[index]
    assert parse({**raw, "food": "yes"})["food"] == ""  # type: ignore[index]
    assert parse(raw)["food"] == ""  # type: ignore[index]


# ----- FD3: the order confirmation --------------------------------------------------------------


def test_the_confirmation_is_the_order_on_its_way_with_its_window() -> None:
    subject = "Order Confirmation for Alex from Chipotle Mexican Grill"
    confirmed = {
        **row("no-reply@doordash.com", subject),
        "body_text": (FIXTURES / "doordash_confirmation.txt").read_text(),
    }
    assert from_email(confirmed) == FoodOrder(
        "Chipotle Mexican Grill", "on_the_way", "DoorDash", "18:03", "18:17"
    )


def test_a_confirmation_without_a_window_is_nothing() -> None:
    subject = "Order Confirmation for Alex from Chipotle Mexican Grill"
    pickup = {**row("no-reply@doordash.com", subject), "body_text": "Your order is ready at 6 PM."}
    assert from_email(pickup) is None
    assert from_email(row("no-reply@doordash.com", subject)) is None


def test_a_window_is_two_times_on_one_day() -> None:
    said = "The estimated delivery time for your order is {}. Track your order"
    assert window(said.format("6:03 PM - 6:17 PM")) == ("18:03", "18:17")
    assert window(said.format("11:50 AM - 12:05 PM")) == ("11:50", "12:05")
    assert window(said.format("12:10 AM - 12:25 AM")) == ("00:10", "00:25")
    assert window(said.format("11:50 PM - 12:05 AM")) == ("", "")  # across midnight
    assert window(said.format("13:00 PM - 14:00 PM")) == ("", "")
    assert window("Thanks for your order") == ("", "")


# ----- FD5: Safeway ---------------------------------------------------------------------------

LA = ZoneInfo("America/Los_Angeles")


def safeway(subject: str, fixture: str, received: str) -> dict[str, str]:
    return {
        "from_address": "safeway@p.safeway.com",
        "subject": subject,
        "body_text": (FIXTURES / fixture).read_text(),
        "received_at": received,
    }


def test_safeways_senders_name_it() -> None:
    assert service("safeway@p.safeway.com") == "Safeway"
    assert service("no-reply@status.safeway.com") == "Safeway"
    assert service("no-reply@groceries.albertsons.com") == ""  # sign-in codes only


def test_safeways_four_emails() -> None:
    placed = from_email(
        safeway("Your delivery order has been placed.", "safeway_placed.txt",
                "2026-11-03T06:04:52+00:00"), LA,
    )  # fmt: skip
    assert placed == FoodOrder(
        "Safeway", "on_the_way", "Safeway", "09:00", "10:00", date(2026, 11, 3), "100000001"
    )
    ready = from_email(
        safeway("Your delivery order is ready!", "safeway_ready.txt", "2026-11-03T15:44:28+00:00"),
        LA,
    )
    assert ready == placed
    out = from_email(
        safeway("Your Safeway order is on its way", "safeway_on_its_way.txt",
                "2026-11-03T17:12:54+00:00"), LA,
    )  # fmt: skip
    assert out is not None and (out.status, out.day, out.window_start, out.order_number) == (
        "out_for_delivery", date(2026, 11, 3), "09:00", "100000001",
    )  # fmt: skip
    delivered = from_email(
        safeway("Your order has been delivered!", "safeway_delivered.txt",
                "2026-11-03T17:44:23+00:00"), LA,
    )  # fmt: skip
    assert delivered is not None
    assert (delivered.status, delivered.order_number, delivered.day) == (
        "delivered", "100000001", date(2026, 11, 3),
    )  # fmt: skip
    assert delivered.delivered_at == datetime(2026, 11, 3, 9, 44, tzinfo=LA)


def test_an_evening_delivery_is_on_its_local_day() -> None:
    """Dec 8's order: delivered at 7:12 pm, the email at 03:12 UTC on the 9th."""
    row = safeway("Your order has been delivered!", "safeway_delivered.txt",
                  "2026-12-09T03:12:49+00:00")  # fmt: skip
    row["body_text"] = row["body_text"].replace("9:44 AM", "7:12 PM")
    order = from_email(row, LA)
    assert order is not None and order.day == date(2026, 12, 8)
    assert order.delivered_at == datetime(2026, 12, 8, 19, 12, tzinfo=LA)


def test_a_stated_time_after_the_email_is_the_emails_time() -> None:
    row = safeway("Your order has been delivered!", "safeway_delivered.txt",
                  "2026-11-03T17:30:00+00:00")  # 9:30, before the 9:44 it states  # fmt: skip
    order = from_email(row, LA)
    assert order is not None
    assert order.delivered_at == datetime(2026, 11, 3, 17, 30, tzinfo=UTC)


@pytest.mark.parametrize(
    "line",
    [
        "Delivery Date & Time Tuesday, November 03, 2026 9:00 AM - 10:00 AM",
        "Delivery Date & Time Tuesday November 03, 2026 9:00 AM - 10:00 AM",
        "Delivery Date & Time Tuesday, Nov 03, 2026 9:00 AM - 10:00 AM",
        "Delivery Date & Time\nTuesday, Nov 03, 2026\n9:00 AM - 10:00 AM",
    ],
)
def test_the_delivery_line_in_each_spelling(line: str) -> None:
    assert safeway_when(line) == (date(2026, 11, 3), "09:00", "10:00")


def test_a_delivery_line_that_isnt_one_days_window_is_none() -> None:
    assert safeway_when("Delivery Date & Time Tuesday, Nov 03, 2026 11:00 PM - 12:00 AM") is None
    assert safeway_when("Delivery Date & Time Tuesday, Smarch 03, 2026 9:00 AM - 10:00 AM") is None
    assert safeway_when("Delivery Date & Time Tuesday, Nov 31, 2026 9:00 AM - 10:00 AM") is None
    assert safeway_when("Your order will arrive today.") is None


def test_without_the_line_or_a_number_it_is_nothing() -> None:
    row = safeway("Your delivery order has been placed.", "safeway_placed.txt",
                  "2026-11-03T06:04:52+00:00")  # fmt: skip
    no_line = {**row, "body_text": row["body_text"].replace("Delivery Date & Time", "")}
    assert from_email(no_line, LA) is None
    no_number = {**row, "body_text": row["body_text"].replace("#100000001", "")}
    assert from_email(no_number, LA) is None


def test_of_safeways_mail_only_its_order_emails_count() -> None:
    """Every Safeway and Albertsons subject on the Pi, 2026-10-21 to 2026-12-09: three orders
    and the rest (ratings, sign-in codes, Dec 8's "Your receipt") make nothing."""
    mail = json.loads((FIXTURES / "safeway_subjects.json").read_text())
    body = (FIXTURES / "safeway_placed.txt").read_text()  # a date line and an order number
    found = []
    for sender, subject, received in mail:
        row = {"from_address": sender, "subject": subject, "received_at": received,
               "body_text": body}  # fmt: skip
        if (o := from_email(row, LA)) is not None:
            found.append((received[:10], o.status))
    assert found == [
        ("2026-11-03", "on_the_way"), ("2026-11-03", "on_the_way"),
        ("2026-11-03", "out_for_delivery"), ("2026-11-03", "delivered"),
        ("2026-11-25", "on_the_way"), ("2026-11-25", "on_the_way"),
        ("2026-11-25", "out_for_delivery"), ("2026-11-25", "delivered"),
        ("2026-12-08", "on_the_way"),
        ("2026-12-09", "out_for_delivery"), ("2026-12-09", "delivered"),
    ]  # fmt: skip
