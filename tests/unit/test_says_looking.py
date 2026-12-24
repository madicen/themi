"""F112c (bug #367, reply 834): a reply that says it's about to look."""

from __future__ import annotations

import pytest

from themi.core.agent import NOT_CHECKED_TEXT, _drop_looking, _says_looking


@pytest.mark.parametrize(
    "said",
    ["The schedule should be published by now\u2014let me check on it.", "Let me look into that.",
     "I'll check on it.", "I'll look it up.", "Checking on that now.", "Let me find out."],
)  # fmt: skip
def test_a_look_happening_now(said: str) -> None:
    assert _says_looking(said)
    assert _drop_looking(said) == NOT_CHECKED_TEXT


@pytest.mark.parametrize(
    "said",
    ["Let me know.", "Want me to check?", "I'll keep an eye on it.", "I'll check in then.",
     "I'll check it again tomorrow.", "I'll start checking it the day before.",
     "I'll check on it the day before it leaves.", "Shall I look it up, or let me check later?",
     "Let me check in with you later.", "You can check the app."],
)  # fmt: skip
def test_not_a_look_happening_now(said: str) -> None:
    assert not _says_looking(said)


def test_only_the_promise_is_cut() -> None:
    assert _drop_looking("Mom flies on the 5th. Let me check on it.") == "Mom flies on the 5th."
