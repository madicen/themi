"""KG2: the CDC's checklists as data, with their credit, and matching in code."""

from __future__ import annotations

import pytest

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
