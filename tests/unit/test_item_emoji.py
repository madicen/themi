"""F98: the household list reads more titles, and only a real, friendly emoji is shown."""

from __future__ import annotations

import pytest

from themi.drawing.emoji import CHORE_ICON, EMOJI, fit, item_emoji, one_emoji
from themi.standard.item_emoji import usable


@pytest.mark.parametrize(
    ("title", "emoji"),
    [
        ("Sharpen Knives", "🔪"),
        ("Add air to prius tires", "🚗"),
        ("Fix the Honda Fit (won't start)", "🚗"),  # what it's about, before "fix"
        ("Buy Mimi food", "🥣"),
        ("Buy a basketball pump", "🛒"),
        ("Unpack", "🧳"),
        ("Assemble a baby kit", "👶"),
        ("Cycle the bottles before the dream feed", "🍼"),
        ("Weigh one 11oz package of silken tofu", "⚖️"),  # was the mail's
        ("Clean the upstairs bathroom: Vacuum the shower", "🚽"),
    ],
)
def test_titles_from_the_pi_that_had_none_or_a_wrong_one(title: str, emoji: str) -> None:
    assert item_emoji(title) == emoji


@pytest.mark.parametrize(
    ("title", "emoji"),
    [("Showering", "🚿"), ("Mopping", "🧹"), ("Return calls", "📞"), ("Organizing", "🧹")],
)
def test_a_word_fits_with_its_other_endings(title: str, emoji: str) -> None:
    assert item_emoji(title) == emoji


@pytest.mark.parametrize("title", ["Caring for Mum", "Book the hall", "Glass for the frame"])
def test_a_word_that_only_looks_like_another_fits_nothing(title: str) -> None:
    assert fit(title) is None


def test_every_emoji_on_the_list_can_be_drawn() -> None:
    assert [e for _, _, e in EMOJI if not one_emoji(e)] == []


@pytest.mark.parametrize("text", ["", "ok", "🎨🎨", "🎨 art", "1", "️"])
def test_what_isnt_one_emoji(text: str) -> None:
    assert one_emoji(text) == ""


def test_one_emoji_can_be_several_characters() -> None:
    assert one_emoji(" 👨‍👩‍👧 ") == "👨‍👩‍👧"
    assert one_emoji("⚖️") == "⚖️"


def test_a_picked_one_comes_after_the_familys_and_the_lists() -> None:
    family = "czl_chores_emoji#_#paw_prints#_#🐾"
    assert item_emoji("Line art", family, "🎨") == "🐾"
    assert item_emoji("Clean the bird cage", "", "🎨") == "🦜"
    assert item_emoji("Line art", "", "🎨") == "🎨"
    assert item_emoji("Line art", CHORE_ICON, "🎨") == "🎨"  # better than the plain default


@pytest.mark.parametrize("answer", ["⚠️", "⏰", "🚨", "words", None, 7])
def test_pressure_and_nonsense_arent_shown(answer: object) -> None:
    assert usable(answer) == ""
