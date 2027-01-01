"""SY3: how the reading voice says what isn't in its list (`story_sounds`), and the clips it
makes (`story_speaker`), with no voice here."""

# ruff: noqa: RUF001  (the signs for sounds)
from __future__ import annotations

import io
import wave

import pytest

from themi_home.story_sounds import said_like, sounds_of, words_of, worked_out
from themi_home.story_speaker import as_wav

KNOWN = {
    "listen": "l ˈ ɪ s ᵊ n", "carry": "k ˈ ɛ ɹ i", "boy": "b ˈ Y", "hop": "h ˈ ɑ p",
    "sit": "s ˈ ɪ t", "paint": "p ˈ A n t", "dish": "d ˈ ɪ ʃ", "bake": "b ˈ A k",
    "add": "ˈ æ d", "ann": "ˈ æ n", "dray": "d ɹ ˈ A", "it's": "ɪ t s", "a": "ə",
}  # fmt: skip


@pytest.mark.parametrize(
    ("word", "sounds"),
    [
        ("listened", "l ˈ ɪ s ᵊ n d"), ("carrying", "k ˈ ɛ ɹ i ɪ ŋ"), ("boy's", "b ˈ Y z"),
        ("carried", "k ˈ ɛ ɹ i d"), ("carries", "k ˈ ɛ ɹ i z"), ("hopped", "h ˈ ɑ p t"),
        ("sitting", "s ˈ ɪ ɾ ɪ ŋ"), ("painted", "p ˈ A n t ᵻ d"), ("dishes", "d ˈ ɪ ʃ ᵻ z"),
        ("baking", "b ˈ A k ɪ ŋ"), ("added", "ˈ æ d ᵻ d"), ("boys'", "b ˈ Y z"),
        ("it's", "ɪ t s"), ("plip", None), ("as", None), ("ing", None),
    ],
)  # fmt: skip
def test_an_ending_is_worked_out(word: str, sounds: str | None) -> None:
    assert sounds_of(word, KNOWN) == sounds


def test_what_it_cant_say_is_named() -> None:
    text = "Allie\u2019s boy listened. Plip! It\u2019s Allie."
    assert words_of(text) == ["allie's", "boy", "listened", "plip", "it's", "allie"]
    more, missing = worked_out(text, KNOWN)
    assert missing == ["allie's", "plip", "allie"] and set(more) == {"listened"}


def test_a_grown_up_says_how() -> None:
    assert said_like("Ann dray a", KNOWN) == "ˈ æ n d ɹ A ə"  # one word, so one stress
    assert said_like("ann plop", KNOWN) is None and said_like(" ", KNOWN) is None
    more, missing = worked_out("Andrea's boy. Andrea.", KNOWN, {"andrea": "ann dray a"})
    assert missing == []
    assert more == {"andrea's": "ˈ æ n d ɹ A ə z", "andrea": "ˈ æ n d ɹ A ə"}


def test_a_clip_is_plain_sound_and_as_loud_as_the_rest() -> None:
    with wave.open(io.BytesIO(as_wav([0.0, 0.1, -0.05], 24000))) as file:
        assert (file.getnchannels(), file.getsampwidth(), file.getframerate()) == (1, 2, 24000)
        assert file.readframes(3) == b"\x00\x00" + (26213).to_bytes(2, "little") + (
            -13106
        ).to_bytes(2, "little", signed=True)
    with pytest.raises(ValueError):
        as_wav([0.0, 0.001], 24000)
