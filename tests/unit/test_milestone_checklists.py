"""KG2: the CDC's checklists as data, with their credit, and matching in code."""

from __future__ import annotations

import json
import re

import pytest

from themi_home.milestones_checklists import DATA, checklists, for_her, match_in_code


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


def test_f86_every_item_speaks_of_her() -> None:
    """The CDC's lists alternate he and she; the data keeps its words, Themi says she."""
    items = checklists()
    for item in items.items:
        assert not re.search(r"\b(he|him|his|himself)\b", item.text, re.I), item.id
    said = {i.id: i.text for i in items.items}
    assert said["4m.social.1"] == "Smiles on her own to get your attention"
    assert said["4m.cognitive.1"] == "If hungry, opens mouth when she sees breast or bottle"
    assert said["18m.movement.4"] == "Feeds herself with her fingers"
    raw = {i["id"]: i["text"] for a in json.loads(DATA.read_text())["ages"] for i in a["items"]}
    assert raw["4m.social.1"] == "Smiles on his own to get your attention"
    assert all(said[k] == text for k, text in raw.items() if for_her(text) == text)


def test_f86_only_whole_pronouns_change() -> None:
    assert for_her("He's with him: this, the other, himself") == (
        "She's with her: this, the other, herself"
    )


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
