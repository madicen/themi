"""F87: each person's pronouns (she, he or they), and Themi's fixed text said with them.

Fixed text about a child is written with "she" ("She could match the socks.") and said
through `spoken`, which puts it in the person's own pronouns, verbs included ("They could",
"they want"). Only Themi's own words, or the CDC's, go through it: never a parent's words,
a title or a name.

"her" is two words in the others ("his" or "him"): it's read as "him" at the end of a
clause or before a word in AFTER_OBJECT, else as "his". `tests/unit/test_spoken.py` has the
cases; a new text with "her" before an unusual word belongs there too."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from typing import Literal, Protocol

Pronoun = Literal["she", "he", "they"]
PRONOUNS: dict[str, str] = {"she": "she/her", "he": "he/him", "they": "they/them"}
DEFAULT: Pronoun = "they"  # nobody has said: never guessed from a name


class Spoken(Protocol):
    @property
    def pronouns(self) -> str: ...


# subject, object, possessive, possessive on its own, reflexive
FORMS: dict[str, dict[str, str]] = {
    "she": {"sub": "she", "obj": "her", "pos": "her", "own": "hers", "self": "herself"},
    "he": {"sub": "he", "obj": "him", "pos": "his", "own": "his", "self": "himself"},
    "they": {"sub": "they", "obj": "them", "pos": "their", "own": "theirs", "self": "themselves"},
}
PART = {"she": "sub", "hers": "own", "herself": "self"}
MASCULINE = {"he": "sub", "him": "obj", "his": "pos", "himself": "self"}
AFTER_OBJECT = set(
    "a about after again an and any as at back because before beside but by doing down for from "
    "how if in into is like now off on once or out over so some soon than that the then there "
    "through to today tomorrow tonight until up what when where while who with without shows "
    "join is was counts pick ready".split()
)
VERBS = {
    "is": "are", "has": "have", "does": "do", "was": "were", "goes": "go", "isn't": "aren't",
    "hasn't": "haven't", "doesn't": "don't", "wasn't": "weren't",
}  # fmt: skip
ASKING = "|".join(("has", "is", "does", "was", "hasn't", "isn't", "doesn't", "wasn't"))
ADVERBS = "just|only|never|still|already|also|always|really|usually"
NOT_VERBS = {"always", "is", "this", "perhaps", "sometimes", "across"}
DONE = "been|got|had|done|gone|planned|started|finished|eaten|woken"  # "she's been": has
# HH1: "Help her get dressed", "Drive her home": after these, "her" is the one it's done to.
LETS = re.compile(r"\b(?:let|lets|letting)\s+$", re.I)
HELPS = re.compile(r"\b(?:help|helps|helping|watch|have)\s+$", re.I)
DOING = set(
    "brush build carry choose clean climb close cook count cut dress draw eat feed find finish "
    "fold get give go hang help hold learn load make mix move open pack pick play pour press "
    "pull push put reach read rinse scoop set sit sort spread stand start stir sweep take tidy "
    "try turn undress wash water wipe with zip".split()
)
TAKES = re.compile(
    r"\b(?:bring|drive|get|give|keep|leave|pick|put|send|take|walk|carry|have)"
    r"(?:s|ing)?\s+$",
    re.I,
)
WHERE_TO = set(
    "home inside outside upstairs downstairs indoors outdoors here along away "
    "together early late everything something".split()
)
WORD = r"[A-Za-z]+(?:['\u2019][a-z]+)?"


def _cased(word: str, like: str) -> str:
    return word[:1].upper() + word[1:] if like[:1].isupper() else word


def _plural_verb(verb: str) -> str:
    """The verb after "they": "wants" is "want", "carries" is "carry", "could" stays."""
    plain = verb.lower().replace("\u2019", "'")
    if plain in VERBS:
        found = VERBS[plain]
        return found.replace("'", "\u2019") if "\u2019" in verb else found
    if not plain.endswith("s") or plain.endswith("ss") or plain in NOT_VERBS:
        return verb
    if plain.endswith("ies") and len(plain) > 4:
        return verb[:-3] + "y"
    if plain.endswith(("ches", "shes", "sses", "xes", "zzes")):
        return verb[:-2]
    return verb[:-1]


def spoken(text: str, pronouns: str, *, either: bool = False) -> str:
    """Text written with "she", in these pronouns. `either`: the text may say "he" too (the
    CDC's items, a line a parent wrote in the help library)."""
    forms = FORMS.get(pronouns, FORMS[DEFAULT])
    if pronouns == "she" and not either:
        return text
    subject = "she|he" if either else "she"
    out = text
    if forms["sub"] == "they":
        out = re.sub(
            rf"\b({ASKING})(\s+)(?={subject}\b)",
            lambda m: _cased(_plural_verb(m[1]), m[1]) + m[2],
            out,
            flags=re.I,
        )
        out = re.sub(
            rf"\b({subject})(['\u2019])s\b(?=(?:\s+(?:{ADVERBS}))?(\s+(?:{DONE})\b)?)",
            lambda m: _cased("they", m[1]) + m[2] + ("ve" if m[3] else "re"),
            out,
            flags=re.I,
        )
        out = re.sub(
            rf"\b({subject})(\s+(?:(?:{ADVERBS})\s+)?)({WORD})",
            lambda m: _cased("they", m[1]) + m[2] + _plural_verb(m[3]),
            out,
            flags=re.I,
        )

    def said(match: re.Match[str]) -> str:
        word = match[0].lower()
        if word == "her":
            after = re.match(r"\s+([A-Za-z]+)", out[match.end() :])
            ends = re.match(r"\s*(?:$|[.,;:?!)<]|\{%|-in\b)", out[match.end() :])
            before, following = out[: match.start()], after[1].lower() if after else ""
            done_to = (
                following in AFTER_OBJECT
                or (LETS.search(before) is not None and following in DOING)
                or (HELPS.search(before) is not None and following in DOING)
                or (TAKES.search(before) is not None and following in WHERE_TO)
            )
            part = "obj" if ends or done_to else "pos"
        else:
            part = PART.get(word) or MASCULINE[word]
        return _cased(forms[part], match[0])

    words = ["she", "her", "hers", "herself", *(MASCULINE if either else ())]
    return re.sub(rf"\b(?:{'|'.join(words)})\b", said, out, flags=re.I)


def shared(people: Iterable[Spoken]) -> str:
    """The pronouns for text about all of these people: theirs when they're the same."""
    found = {p.pronouns for p in people}
    return found.pop() if len(found) == 1 else DEFAULT


def spoken_filter(household: Callable[[], Iterable[Spoken]]) -> Callable[..., str]:
    """The templates' `spoken`: with a person, in their pronouns; with none, for text about
    the household's children in general."""

    def apply(text: str, who: Spoken | None = None, either: bool = False) -> str:
        pronouns = who.pronouns if who else shared(household())
        return type(text)(spoken(str(text), pronouns, either=either))  # Markup stays Markup

    return apply
