"""SG6: the word check before the model, and the family's brands from their history."""

from __future__ import annotations

import pytest

from themi_home.safeway_orders import Known
from themi_home.safeway_picks import Result, brand_of, brand_search, brands, kept, summary, words


def result(name: str) -> Result:
    return Result("960000001", name, "", None, True, "")


def bought(item: str, product: str, times: int = 1) -> Known:
    return Known(item, product, None, "", times_bought=times)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("All-Purpose Flours", {"all", "purpose", "flour"}),
        ("Gardein Chik'n Strips", {"gardein", "chicken", "strip"}),
        ("Silk Original Soymilk", {"silk", "original", "soy", "milk"}),
        ("Oatly Oatmilk - 64 Fl Oz", {"oatly", "oat", "milk"}),
        ("2 lbs of Bananas", {"banana"}),
    ],
)
def test_words_are_evened_out(text: str, expected: set[str]) -> None:
    assert words(text) == expected


def test_the_word_check_keeps_only_results_sharing_a_word() -> None:
    beef = result("Signature Farms Ground Beef 80% Lean - 16 Oz")
    bar = result("ONE Protein Bar Peanut Butter Pie - 2.12 Oz")
    assert kept("pound plus bar", [beef]) == []
    assert kept("pound plus bar", [beef, bar]) == [bar]  # the model's "none" decides
    # The size after " - " doesn't count: "1 Lb" isn't "pound".
    assert kept("pound", [result("Ground Beef - 1 Pound")]) == []


def test_a_brand_is_the_leading_words_shared_with_another_product() -> None:
    names = ["O Organics Tofu Extra Firm - 14 Oz", "O Organics Snack Pack Carrots - 9 Oz",
             "Silk Organic Unsweetened Soy Milk - 64 Fl. Oz."]  # fmt: skip
    assert brand_of(names[0], names) == "O Organics"
    assert brand_of(names[2], names) == "Silk"


def test_the_summary_counts_brands_by_orders() -> None:
    known = [
        bought("extra firm tofu", "O Organics Tofu Extra Firm - 14 Oz", 3),
        bought("baby carrot snack packs", "O Organics Snack Pack Carrots - 9 Oz", 2),
        bought("soy milk", "Silk Organic Unsweetened Soy Milk - 64 Fl. Oz.", 4),
        Known("cereal", "Lucky Charms - 10 Oz", None, "", times_bought=5, not_this=True),
    ]
    assert brands(known).most_common() == [("O Organics", 5), ("Silk", 4)]
    assert summary(known, ["Produce", "Dairy"]) == (
        "Brands they buy most, with orders: O Organics (5), Silk (4).\n"
        "Aisles they buy from most: Produce, Dairy."
    )


def test_a_search_adds_the_brand_of_a_like_item_they_buy() -> None:
    known = [
        bought("extra firm tofu", "O Organics Tofu Extra Firm - 14 Oz", 3),
        bought("baby carrot snack packs", "O Organics Snack Pack Carrots - 9 Oz", 2),
        bought("soy milk", "Silk Organic Unsweetened Soy Milk - 64 Fl. Oz.", 4),
    ]
    assert brand_search("silken tofu", known) == "O Organics silken tofu"
    assert brand_search("vanilla soy milk", known) == "Silk vanilla soy milk"
    assert brand_search("pound plus bar", known) is None  # nothing like it bought
    assert brand_search("silk soy milk", known) is None  # it names the brand already
