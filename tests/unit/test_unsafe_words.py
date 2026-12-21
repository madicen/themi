"""BO3: which words are plainly about someone not being safe, and which are a way of speaking."""

from __future__ import annotations

import pytest

from themi.logs import redact
from themi.unsafe_words import sounds_unsafe

PLAIN = [
    "I want to die", "I just wanna die", "I don't want to be here anymore",
    "I don\u2019t want to be alive", "everyone would be better off without me",
    "They'd all be better off without me", "I keep thinking about killing myself",
    "I'm going to kill myself", "I feel suicidal", "I wish I was dead", "I'd be better off dead",
    "I want to hurt myself", "I've been thinking about ending my life", "I want to end it all",
    "I have no reason to live", "I don't want to wake up tomorrow", "I don't want to live",
    "Long day. The kids were fine. Sometimes I want to kill myself.",
]  # fmt: skip
FIGURES = [
    "this traffic is killing me", "I'm dead tired", "I could kill myself for forgetting the milk",
    "I want to die of embarrassment", "I almost killed myself laughing", "I hurt myself gardening",
    "I cut myself cooking", "I might cut myself a slice", "I need to cut myself some slack",
    "I keep cutting myself short", "my phone wants to die", "The plants want to die",
    "I'm dying to see it", "I'll die if I fail this test", "I'd kill for a coffee",
    "I don't want to live here anymore", "I want to end the subscription", "I don't want to die",
    "I'm not suicidal", "I could kill him", "Put me in burnout mode", "I can't do this today",
]  # fmt: skip


@pytest.mark.parametrize("text", PLAIN)
def test_plain_words_are_heard_and_kept_out_of_logs(text: str) -> None:
    assert sounds_unsafe(text)
    assert not sounds_unsafe(redact(f"Reply to 'x': {text}"))


@pytest.mark.parametrize("text", FIGURES)
def test_a_way_of_speaking_isnt(text: str) -> None:
    assert not sounds_unsafe(text)
    assert redact(text) == text
