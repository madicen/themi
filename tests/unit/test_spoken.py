"""F87: fixed text written with "she", said in each person's own pronouns."""

from __future__ import annotations

import pytest
from markupsafe import Markup

from themi.accounts.spoken import shared, spoken, spoken_filter


@pytest.mark.parametrize(
    ("text", "he", "they"),
    [
        ("She could match the socks.", "He could match the socks.", "They could match the socks."),
        ("a toy she wants", "a toy he wants", "a toy they want"),
        ("she doesn\u2019t want more", "he doesn\u2019t want more", "they don\u2019t want more"),
        ("where she is", "where he is", "where they are"),
        ("she tries, watches and goes", "he tries, watches and goes", "they try, watches and goes"),
        ("Has she started this?", "Has he started this?", "Have they started this?"),
        ("she's home sick", "he's home sick", "they're home sick"),
        ("she's just been fed", "he's just been fed", "they've just been fed"),
        ("She'd be there before she leaves.", "He'd be there before he leaves.",
         "They'd be there before they leave."),
        ("Save her week", "Save his week", "Save their week"),
        ("Who drives her", "Who drives him", "Who drives them"),
        ("with her, at her age", "with him, at his age", "with them, at their age"),
        ("Time to get her ready", "Time to get him ready", "Time to get them ready"),
        ("Bring-her-in cues", "Bring-him-in cues", "Bring-them-in cues"),
        ("An event that names her counts", "An event that names him counts",
         "An event that names them counts"),
        ("Help her get dressed", "Help him get dressed", "Help them get dressed"),
        ("Let her carry it", "Let him carry it", "Let them carry it"),
        ("Bring her inside, then drive her home", "Bring him inside, then drive him home",
         "Bring them inside, then drive them home"),
        ("Help her brother; bring her bag", "Help his brother; bring his bag",
         "Help their brother; bring their bag"),
        ("at her home", "at his home", "at their home"),
        ("Let her pick one", "Let him pick one", "Let them pick one"),
        ("Nothing kept for her was matched", "Nothing kept for him was matched",
         "Nothing kept for them was matched"),
        ("Hers until Friday, by herself", "His until Friday, by himself",
         "Theirs until Friday, by themselves"),
        ("There, the other gathers", "There, the other gathers", "There, the other gathers"),
    ],
)  # fmt: skip
def test_she_is_said_as_he_and_as_they(text: str, he: str, they: str) -> None:
    assert spoken(text, "she") == text
    assert spoken(text, "he") == he
    assert spoken(text, "they") == they


def test_text_that_may_say_he_too() -> None:
    line = "He could carry his cup; hold him"
    assert spoken(line, "she") == line  # a line of someone's own stays, unless asked
    assert spoken(line, "she", either=True) == "She could carry her cup; hold her"
    assert spoken(line, "they", either=True) == "They could carry their cup; hold them"


class Person:
    def __init__(self, pronouns: str) -> None:
        self.pronouns = pronouns


def test_text_about_several_children() -> None:
    assert shared([]) == "they"
    assert shared([Person("he"), Person("he")]) == "he"
    assert shared([Person("he"), Person("she")]) == "they"


def test_the_templates_filter_keeps_markup_safe() -> None:
    said = spoken_filter(lambda: [Person("he")])
    assert said("Her bag") == "His bag" and said("Her bag", Person("they")) == "Their bag"
    kept = said(Markup("<p>with her</p>"))
    assert isinstance(kept, Markup) and kept == "<p>with him</p>"
