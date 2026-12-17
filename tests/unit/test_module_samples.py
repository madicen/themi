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
