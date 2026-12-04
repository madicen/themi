"""F77b (from the household mock-up, 4 Dec): with no colours chosen on Wall frames, people are
coloured by their place from all seven person colours: green, rose, blue, amber, then teal,
plum and slate, so a fifth and sixth person aren't green and rose again. An eighth cycles."""

from __future__ import annotations

from dataclasses import replace

import pytest

from tests.fixtures.family import SeededFamily
from themi.accounts import Member
from themi_home.wall_columns import TONES, default_layout

NAMES = ["Alex", "Sam", "Riley", "Jordan", "Casey", "Morgan", "Robin", "Lee"]


@pytest.fixture
def people(family: SeededFamily) -> list[Member]:
    return [replace(family.erin, id=100 + i, name=name) for i, name in enumerate(NAMES)]


def test_six_people_get_six_colours_and_together_purple(people: list[Member]) -> None:
    laid = default_layout(people[:6])
    tones = {p.name: p.tone for p in laid}
    assert tones == {
        "Alex": "p0",
        "Sam": "p1",
        "Riley": "p2",
        "Together": "family",
        "Jordan": "p3",
        "Casey": "p4",
        "Morgan": "p5",
    }
    assert {"p4", "p5"} <= set(TONES)  # colours Wall frames offers


def test_four_people_keep_the_colours_they_had(people: list[Member]) -> None:
    assert [p.tone for p in default_layout(people[:4]) if p.member] == ["p0", "p1", "p2", "p3"]


def test_the_seventh_is_slate_and_an_eighth_cycles_to_green(people: list[Member]) -> None:
    tones = [p.tone for p in default_layout(people) if p.member]
    assert tones[6:] == ["p6", "p0"]
