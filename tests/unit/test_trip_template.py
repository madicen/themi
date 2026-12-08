"""VA11: the Trips page writes readiness lines with `line_of`; each reads back the same."""

from __future__ import annotations

import pytest

from themi_home.trip_template import DEFAULT_TEMPLATE, condition_words, line_of, parse_item


@pytest.mark.parametrize("line", DEFAULT_TEMPLATE)
def test_every_default_line_reads_back_the_same(line: str) -> None:
    item = parse_item(line)
    assert parse_item(line_of(item)) == item


def test_a_line_drops_the_empty_parts_at_its_end() -> None:
    assert line_of(parse_item("Headphones | each | packing | |")) == "Headphones | each | packing"
    assert line_of(parse_item("Check the stove | themi | leaving day | | oven")) == (
        "Check the stove | Themi | leaving day | | oven"
    )


def test_conditions_in_words() -> None:
    assert condition_words("") == "Every trip"
    assert condition_words("empty house") == "Nobody's home"
    assert condition_words("3+ nights") == "3 nights or more"
    assert condition_words("something new") == "Something new"
