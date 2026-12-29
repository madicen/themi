"""A contact as a file (vCard, RFC 6350 and the version 3 most servers still write)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from themi.contacts.contact import Contact, birthday_words

LINE = re.compile(r'^(?:[\w-]+\.)?([\w-]+)((?:;(?:"[^"]*"|[^":;])*)*):(.*)$', re.DOTALL)
BIRTHDAY = re.compile(r"^(\d{4}|--)-?(\d{2})-?(\d{2})")
NO_YEAR = 1604  # what Apple writes for "no year"


@dataclass(frozen=True)
class Card:
    contact: Contact
    also: tuple[str, ...] = ()  # what else they're called: a nickname, a company


def read_card(text: str) -> Card | None:
    """None for a card that isn't a person or a company (a list of others), or has no name."""
    phones: list[str] = []
    emails: list[str] = []
    said: dict[str, str] = {}
    for line in re.sub(r"\r?\n[ \t]", "", text).splitlines():
        found = LINE.match(line)
        if found is None:
            continue
        name, value = found[1].upper(), found[3].strip()
        if not value:
            continue
        if name == "TEL":
            phones.append(_plain(value.removeprefix("tel:")))
        elif name == "EMAIL":
            emails.append(_plain(value.removeprefix("mailto:")))
        else:
            said.setdefault(name, value)
    if "group" in {said.get(k, "").lower() for k in ("KIND", "X-ADDRESSBOOKSERVER-KIND")}:
        return None
    parts = [_plain(p) for p in re.split(r"(?<!\\);", said.get("N", ""))]
    family, given = (*parts, "", "")[:2]
    company = _plain(re.split(r"(?<!\\);", said.get("ORG", ""))[0])
    called = _plain(said.get("FN", "")) or " ".join(p for p in (given, family) if p) or company
    if not called:
        return None
    also = tuple(a for a in (_plain(said.get("NICKNAME", "")), company) if a)
    contact = Contact(called, tuple(phones), tuple(emails), _birthday(said.get("BDAY", "")))
    return Card(contact, also)


def _plain(value: str) -> str:
    text = re.sub(r"\\(.)", lambda m: " " if m[1] in "nN" else m[1], value, flags=re.DOTALL)
    return " ".join(text.split())


def _birthday(said: str) -> str:
    found = BIRTHDAY.match(said)
    if found is None:
        return ""
    year = 0 if found[1] == "--" else int(found[1])
    return birthday_words(int(found[2]), int(found[3]), None if year in (0, NO_YEAR) else year)
