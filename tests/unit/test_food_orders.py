"""FD1: the DoorDash rule and the delivery services' addresses."""

from __future__ import annotations

import json
from pathlib import Path

from themi_google.deliveries import parse
from themi_google.food_orders import FoodOrder, from_email, service, window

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
