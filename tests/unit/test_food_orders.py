"""FD1: the DoorDash rule and the delivery services' addresses."""

from __future__ import annotations

import json
from pathlib import Path

from themi_google.deliveries import parse
from themi_google.food_orders import FoodOrder, from_email, service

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
