"""SY3: how the reading voice says a word. It has a list of 178,000 words with their sounds, and
leaves out of a sentence, without a word about it, any that isn't there: "carrying", "boy's", a
nickname. Here the ordinary endings are worked out from the word they're put on, and what's still
missing is named, so a story isn't read with a hole in it. No database, clock or audio here.

The endings follow English as the list itself writes them (misaki's rules, Apache 2.0).
"""

# ruff: noqa: RUF001, RUF003  (the signs for sounds)
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from pathlib import Path

WORD = re.compile(r"[a-z]+(?:'[a-z]+)*'?")
_APOSTROPHES = str.maketrans({"\u2019": "'", "\u2018": "'"})
_VOICELESS_S, _HISSES = frozenset("ptkfθ"), frozenset("szʃʒʧʤ")
_VOICELESS_D = frozenset("pkfθʃsʧ")
_TAPS = frozenset("AIOWYiuæɑəɛɪɹʊʌ")  # after one of these, "t" is the soft one in "sitting"

Sounds = Mapping[str, str]  # a word's sounds, as the list writes them: "k ˈ æ t"


def read(path: Path) -> dict[str, str]:
    found: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        word, _, sounds = line.partition(" ")
        if sounds:
            found.setdefault(word, sounds)
    return found


def words_of(text: str) -> list[str]:
    """Each different word, as the voice looks it up, in order."""
    return list(dict.fromkeys(WORD.findall(text.translate(_APOSTROPHES).lower())))


def _with_s(sounds: str) -> str:
    last = sounds[-1]
    return sounds + (" s" if last in _VOICELESS_S else " ᵻ z" if last in _HISSES else " z")


def _with_ed(sounds: str) -> str:
    last, before = sounds[-1], sounds[-3:-2]
    if last == "t":
        return (sounds[:-1] + "ɾ" if before in _TAPS else sounds) + " ᵻ d"
    return sounds + (" ᵻ d" if last == "d" else " t" if last in _VOICELESS_D else " d")


def _with_ing(sounds: str) -> str:
    if sounds[-1] == "t" and sounds[-3:-2] in _TAPS:
        sounds = sounds[:-1] + "ɾ"
    return sounds + " ɪ ŋ"


def _stems(word: str, ending: str) -> Iterable[str]:
    """What an ending was put on: listen-ed, hopp-ed, lov-ed, carri-ed."""
    stem = word[: -len(ending)]
    yield stem
    if len(stem) > 2 and stem[-1] == stem[-2]:
        yield stem[:-1]
    yield stem + "e"
    if stem.endswith("i"):
        yield stem[:-1] + "y"


def sounds_of(word: str, known: Sounds) -> str | None:
    """A word's sounds, its ending worked out if it has to be; None when it can't be said."""
    if word in known:
        return known[word]
    if word.endswith("'") and len(word) > 1:  # the foxes'
        return sounds_of(word[:-1], known)
    if word.endswith("'s"):
        stem = sounds_of(word[:-2], known)
        return _with_s(stem) if stem else None
    for ending, put in (("ing", _with_ing), ("ed", _with_ed), ("es", _with_s), ("s", _with_s)):
        if word.endswith(ending) and len(word) > len(ending) + 1:
            for stem in _stems(word, ending):
                if stem in known:
                    return put(known[stem])
    return None


def said_like(like: str, known: Sounds) -> str | None:
    """SY4: a grown-up's "how do you say this?", in words the voice knows ("alley", "ann dray
    uh"), run together as one word. None when one of those isn't known either."""
    parts = [sounds_of(w, known) for w in words_of(like)]
    if not parts or None in parts:
        return None
    whole = " ".join(p for p in parts if p)
    first = whole.find("ˈ")  # one word has one stress
    return whole[: first + 1] + whole[first + 1 :].replace("ˈ ", "") if first >= 0 else whole


def worked_out(
    text: str, known: Sounds, likes: Mapping[str, str] | None = None
) -> tuple[dict[str, str], list[str]]:
    """What to add to the voice's list for this text, and the words it still couldn't say."""
    more: dict[str, str] = {}
    missing: list[str] = []
    own = {w: s for w, like in (likes or {}).items() if (s := said_like(like, known))}
    everything = {**known, **own}
    for word in words_of(text):
        found = own.get(word) or sounds_of(word, everything)
        if found is None:
            stem = word.removesuffix("'s").removesuffix("'")  # asked about once
            missing += [stem] if stem not in missing else []
        elif known.get(word) != found:
            more[word] = found
    return more, missing
