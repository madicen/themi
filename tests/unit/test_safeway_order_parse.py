"""SG1: Safeway's itemized emails read by rule, from the Pi's real Dec 8 delivered email
(anonymised) and FD5's trimmed fixtures."""

from __future__ import annotations

from pathlib import Path

from themi_home.safeway_orders import (
    Line,
    OutOfStock,
    Substitution,
    order_number,
    parse,
    product_size,
    stage_of,
)

FIXTURES = Path(__file__).parents[1] / "fixtures" / "food_emails"
FULL = (FIXTURES / "safeway_receipt_full.txt").read_text()


def test_every_line_is_read_and_adds_up_to_safeways_own_count() -> None:
    parsed = parse(FULL)
    assert parsed.count == 46
    assert sum(line.qty for line in parsed.lines) == 46
    assert parsed.adds_up
    assert len(parsed.lines) == 24


def test_a_line_has_its_quantity_name_price_and_aisle() -> None:
    lines = parse(FULL).lines
    assert lines[0] == Line(
        1, "Spindrift Sparkling Water Raspberry Lime - 8-12 Fl. Oz.", 849, "Beverages"
    )
    reeses = next(line for line in lines if line.name.startswith("Reeses"))
    assert reeses == Line(2, "Reeses Puffs Cereal - 29 Oz", 1598, "Breakfast & Cereal")
    assert reeses.size == "29 Oz"


def test_savings_lines_are_never_aisles() -> None:
    aisles = {line.aisle for line in parse(FULL).lines}
    assert not any("Savings" in a or "Price" in a or "$" in a for a in aisles)
    tofu = [line for line in parse(FULL).lines if "Tofu" in line.name]
    assert {line.aisle for line in tofu} == {"Fruits & Vegetables"}


def test_substitutions_and_out_of_stocks() -> None:
    parsed = parse(FULL)
    assert parsed.substitutions == [
        Substitution("O Organics Tofu Extra Firm - 14 Oz", 4, "Azumaya Tofu Extra Firm - 14 Oz", 2)
    ]
    assert parsed.out_of_stock == [OutOfStock("Amy's Vegan Spinach Ravioli Bowl - 9 Oz", 2, 1)]


def test_fd5s_trimmed_emails_still_read() -> None:
    placed = parse((FIXTURES / "safeway_placed.txt").read_text())
    assert [(line.qty, line.name) for line in placed.lines] == [
        (1, "Signature SELECT Diced Petite Tomatoes - 14.5 Oz"),
        (4, "O Organics Tofu Extra Firm - 14 Oz"),
    ]
    assert placed.lines[1].price_cents == 1396
    assert parse((FIXTURES / "safeway_on_its_way.txt").read_text()).lines == []


def test_a_count_that_doesnt_add_up_is_noticed() -> None:
    body = "Order Details\n2x\nEggs - 12 Count\n$5.00\nItems (3)\n"
    assert not parse(body).adds_up


def test_no_order_details_is_nothing() -> None:
    assert parse("Your verification code is 123456").lines == []
    assert parse("").lines == []


def test_stages_and_order_number() -> None:
    assert stage_of("Your delivery order has been placed.") == "placed"
    assert stage_of("Your delivery order is ready!") == "picked"
    assert stage_of("Your  receipt") == "picked"
    assert stage_of("Your order has been delivered!") == "delivered"
    assert stage_of("Your Safeway order is on its way") is None
    assert stage_of("Your recent Safeway online order #193607358") is None
    assert order_number(FULL) == "100000003"


def test_sizes() -> None:
    assert product_size("Amy's Pad Thai - 9.5 Oz") == "9.5 Oz"
    assert product_size("MorningStar Farms Corn Dogs - 4 - 10 Oz") == "10 Oz"
    assert product_size("Heirloom Tomato") == ""
