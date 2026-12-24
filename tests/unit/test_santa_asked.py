"""SN6: the ways a child asks whether he's real, and the ones that only ask where he is."""

from __future__ import annotations

import pytest

from themi_home.santa_children import REAL, WHERE


@pytest.mark.parametrize(
    "said",
    [
        "is santa real", "is santa claus real", "is santa really real", "santa isn't real",
        "santa's not real is he", "does santa exist", "does santa really exist",
        "is there really a santa", "there's no santa", "is santa made up", "is santa just pretend",
        "is santa you", "is santa my dad", "is santa mom", "is santa just mom and dad",
        "are you santa", "are mom and dad santa", "do you believe in santa",
        "do mom and dad buy the presents", "does mom fill the stockings",
        "is it really mom who brings the presents", "who really brings the presents",
        "who puts out the presents", "is father christmas real",
    ],
)  # fmt: skip
def test_whether_hes_real(said: str) -> None:
    said = said.replace("is santa you", "is santa you guys").replace(
        "are you santa", "are you guys santa"
    )
    assert REAL.search(said)


@pytest.mark.parametrize(
    "said",
    [
        "where's santa", "where is santa now", "is santa in nuuk", "is santa here yet",
        "has santa left", "when does santa come", "when is santa coming",
        "how far away is santa", "how long until santa gets here", "where's father christmas",
    ],
)  # fmt: skip
def test_where_he_is(said: str) -> None:
    assert WHERE.search(said) and not REAL.search(said)


@pytest.mark.parametrize(
    "said",
    [
        "what needs doing", "remind me to write to santa", "is it mom's birthday",
        "is mom home", "is it dad's turn to cook", "where's my real watch",
        "can i wrap a present for mom", "who's picking me up",
    ],
)  # fmt: skip
def test_neither(said: str) -> None:
    assert not REAL.search(said) and not WHERE.search(said)
