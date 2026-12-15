"""KG2: the CDC's checklists as data, with their credit, and matching in code."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime

import pytest

from themi.accounts import Child
from themi_home.milestones_checklists import checklists, match_in_code


def test_the_data_loads_with_its_credit() -> None:
    data = checklists()
    assert data.credit == "Source: CDC"
    assert "does not imply endorsement by the CDC" in data.no_endorsement
    assert "cdc.gov/ActEarly" in data.free_at
    assert [label for _, label in data.ages] == [
        "2 months", "4 months", "6 months", "9 months", "1 year", "15 months", "18 months",
        "2 years", "30 months", "3 years", "4 years", "5 years",
    ]  # fmt: skip
    six = [i.text for i in data.for_age(6)]
    assert "Rolls from tummy to back" in six and "Laughs" in six
    assert len(data.items) == 159 and len({i.id for i in data.items}) == 159
    assert (
        data.checklist_for(4) == 4 and data.checklist_for(5) == 4 and data.checklist_for(1) is None
    )


@pytest.mark.parametrize(
    ("pronouns", "others"),
    [
        ("she", "he|him|his|himself"),
        ("he", "she|her|hers|herself"),
        ("they", "he|him|his|himself|she|her|hers|herself"),
    ],
)
def test_f87_every_item_is_in_the_childs_pronouns(pronouns: str, others: str) -> None:
    """F86, F87: the CDC's lists alternate he and she; the data keeps its words."""
    child = Child(1, "Sam", "", date(2026, 8, 14), datetime(2026, 8, 14, tzinfo=UTC), pronouns)
    for item in checklists().items:
        assert not re.search(rf"\b({others})\b", item.said(child), re.I), item.id
    smiles = checklists().item("4m.social.1")
    assert smiles is not None and smiles.text == "Smiles on his own to get your attention"
    own = {"she": "her", "he": "his", "they": "their"}[pronouns]
    assert smiles.said(child) == f"Smiles on {own} own to get your attention"


@pytest.mark.parametrize(
    ("said", "months", "item"),
    [
        ("She rolled over!", 4, "6m.movement.1"),
        ("Allie sat up on her own", 8, "9m.movement.4"),
        ("She laughed at the dog", 5, "6m.social.3"),
        ("She waved bye-bye to grandpa", 11, "12m.language.1"),
        ("she clapped when excited", 13, "15m.social.3"),
        ("pulled herself up to stand", 10, "12m.movement.1"),
        ("First time she grabbed Dad's glasses", 4, None),
        ("She waved bye-bye", 2, None),  # the 1-year list is too far ahead of her
    ],
)
def test_matching_from_words_without_a_model(said: str, months: int, item: str | None) -> None:
    found = match_in_code(said, months)
    assert (found.id if found else None) == item
