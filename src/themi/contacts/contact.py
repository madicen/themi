"""One person in someone's contacts, whichever service keeps them, and the same person in two."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date

WORD = re.compile(r"\w[\w'-]*")
SAME_DIGITS = 9  # of a number's end: "+1 303 555 0101" is "(303) 555-0101"


@dataclass(frozen=True)
class Contact:
    name: str
    phones: tuple[str, ...] = ()
    emails: tuple[str, ...] = ()
    birthday: str = ""  # "4 March", or "4 March 1990"


def birthday_words(month: int, day: int, year: int | None = None) -> str:
    """Empty when there's no such day."""
    try:
        when = date(year or 2000, month, day)
    except ValueError:
        return ""
    words = f"{when.day} {when:%B}"
    return f"{words} {year}" if year else words


def words_of(text: str) -> list[str]:
    """Its words, to compare: no capitals, accents or dots ("Dr. José" is "dr", "jose")."""
    plain = unicodedata.normalize("NFKD", text.replace("\N{RIGHT SINGLE QUOTATION MARK}", "'"))
    plain = "".join(c for c in plain if not unicodedata.combining(c)).casefold()
    return WORD.findall(plain)


def matches(query: str, *names: str) -> bool:
    """Whether each word of `query` begins a word of one of the names."""
    asked, there = words_of(query), [w for n in names for w in words_of(n)]
    return bool(asked) and all(any(t.startswith(a) for t in there) for a in asked)


def merged(books: Sequence[Sequence[Contact]]) -> list[Contact]:
    """The contacts of several books, someone who's in more than one of them once. Two in the
    same book stay two: their owner keeps them apart."""
    people: list[Contact] = []
    for book in books:
        before = len(people)
        taken: set[int] = set()
        for contact in book:
            same = next(
                (i for i in range(before) if i not in taken and _same(people[i], contact)), None
            )
            if same is None:
                people.append(contact)
            else:
                taken.add(same)
                people[same] = _together(people[same], contact)
    return people


def _number(phone: str) -> str:
    digits = re.sub(r"\D", "", re.split(r"(?:;|,|x|ext)", phone.lower())[0]).lstrip("0")
    return digits[-SAME_DIGITS:]


def _same(one: Contact, other: Contact) -> bool:
    """A number or address in common isn't enough on its own (a family has one phone at home),
    nor is a first name."""
    if one.birthday and other.birthday and one.birthday.split()[:2] != other.birthday.split()[:2]:
        return False
    a, b = set(words_of(one.name)), set(words_of(other.name))
    if not a or not b:
        return False
    shared = bool(
        {_number(p) for p in one.phones} & {_number(p) for p in other.phones} - {""}
        or {e.lower() for e in one.emails} & {e.lower() for e in other.emails}
    )
    return (a == b and len(a) > 1) or (shared and (a <= b or b <= a))


def _together(one: Contact, other: Contact) -> Contact:
    return Contact(
        max(one.name, other.name, key=lambda n: len(words_of(n))),
        _once((*one.phones, *other.phones), _number),
        _once((*one.emails, *other.emails), str.lower),
        max(one.birthday, other.birthday, key=len),
    )


def _once(values: Iterable[str], key: Callable[[str], str]) -> tuple[str, ...]:
    seen: dict[str, str] = {}
    for value in values:
        seen.setdefault(key(value), value)
    return tuple(seen.values())
