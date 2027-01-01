"""MP12 to MP14: the sample chat on a module's page ("What it's like")."""

from __future__ import annotations

import re

import pytest

from themi.channels.pda import find_demands
from themi.config import available_modules
from themi.modules import Module

WITH = {name: cls for name, cls in available_modules().items() if cls.sample}


@pytest.mark.parametrize(("name", "cls"), WITH.items(), ids=list(WITH))
def test_a_sample_is_short_and_reads_as_themi_does(name: str, cls: type[Module]) -> None:
    assert 2 <= len(cls.sample) <= 4
    themis = [said.words for said in cls.sample if not said.me]
    assert themis, "Themi says something in it"
    for said in cls.sample:
        assert said.words == said.words.strip() and len(said.words) <= 160
    for words in themis:
        assert find_demands(words) == [], words  # it would pass the PDA shield
        assert not re.search(r"\benergy\b|\bscore|\bcapacity\b|\d\s*/\s*10\b", words, re.I), words
        assert not re.search(r"\b(?:she|her|hers|he|him|his)\b", words, re.I), words
    everything = " ".join(said.words for said in cls.sample)
    assert not re.search(r"@|https?://|\b1Z\w{8,}|\b\d{10,}\b", everything)  # the repo's public


# No sample, and why: nobody talks with these or hears from them by themselves.
WITHOUT = {
    "claude": "an AI backend",
    "cloudflare": "an AI backend, for pictures",
    "gemini": "an AI backend",
    "openai_compatible": "an AI backend",
    "telegram": "where people talk with Themi, not something it says",
    "discord": "where people talk with Themi, not something it says",
    "slack": "where people talk with Themi, not something it says",
    "web_chat": "where people talk with Themi, not something it says",
    "google": "links accounts, for other modules",
    "gmail": "reads mail, for the email modules",
    "microsoft": "signs in to accounts, for other modules",
    "outlook_calendar": "reads and writes calendars, for the modules that show what's on",
    "outlook_mail": "reads mail, for the email modules",
    "imap_mail": "reads mail, for the email modules",
    "contact_books": "asks the contact services, for the module that looks someone up",
    "google_contacts": "looks in contacts, for the module that answers",
    "outlook_contacts": "looks in contacts, for the module that answers",
    "carddav": "looks in contacts, for the module that answers",
    "calendars": "reads the calendar services, for the modules that show what's on",
    "mail": "keeps the mail that Gmail reads, for the email modules",
    "google_tasks": "tasks said to a speaker come in quietly",
    "calendar_busy": "holds messages back; it has none",
    "calendar_copies": "copies events quietly",
    "google_calendar": "reads and writes calendars, for the modules that show what's on",
    "caldav": "reads and writes calendars, for the modules that show what's on",
    "calendar_links": "added on the website; what's on them shows with everything else",
    "calendar_moves": "moves an event from a tap on the wall card; nobody talks with it",
    "cozyla_chores": "keeps the Cozyla wall in step",
    "cozyla_todos": "keeps the Cozyla wall in step",
    "image_generation": "draws for other modules (step pictures)",
    "item_emoji": "an emoji beside a task, not a message",
    "reactions": "learns from a tap; it says nothing back",
    "wrong_replies": "keeps a reply for review; it says nothing back",
    "account_migration": "done on its own page, step by step",
    "children": "the stages' settings; the stage modules do the talking",
    "wall": "a page to look at",
    "keep": "groceries said to a speaker come in quietly",
    "ourgroceries": "keeps the list in step with the app",
}


def test_every_module_has_a_sample_or_a_reason_not_to() -> None:
    shipped = available_modules()
    assert set(shipped) - set(WITH) - set(WITHOUT) == set(), "a sample, or a reason in WITHOUT"
    assert set(WITH) & set(WITHOUT) == set()
    assert set(WITHOUT) <= set(shipped)
    assert all(WITHOUT.values())


def test_a_childs_sample_compares_and_grades_nothing() -> None:
    """The Children Master Plan's rules: no points, streaks, praise for scoring or catching up."""
    grading = (
        r"\b(?:points?|streaks?|stars?|rewards?|behind|ahead|better|best|late|should|percent)\b|%"
    )
    children = [
        cls for cls in WITH.values() if cls.group is not None and cls.group.id == "children"
    ]
    assert (
        len(children) == 9
    )  # the stages, Santa (SN1), two homes (HH15), New Year (NY1), stories (SY1)
    for cls in children:
        for said in cls.sample:
            assert not re.search(grading, said.words, re.I), said.words
