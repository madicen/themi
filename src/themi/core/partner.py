"""Who a message is about: the person saying it, or someone else here (bug #126).

Michael wrote "Erin is absolutely overwhelmed right now", then "What's on her plate?", and
got his own day pared down and his own day listed, three times. A message is about someone
else when it names them (their name, "my wife", "she", "him"...) and the nearest such word
before what it says is theirs, not "I" or "me": "I'm worried she's overwhelmed" is about
her, "I'm overwhelmed with Erin's stuff" is about the speaker.

HH8: for any household. "My wife" and "him" mean the one person they fit: the one partner
they chose on Your people (or, with none chosen, the only other adult here). With more than
one, nobody is picked: `who_is` says which there are, for the model to ask. After a child or
someone who isn't here was named ("Robin's sick", "my mom called"), a pronoun is theirs.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from themi.accounts import Member
from themi.core.wording import or_list

if TYPE_CHECKING:
    from themi.accounts import AccountStore

RELATIONS = {"wife": "she", "husband": "he", "partner": "", "spouse": ""}
PRONOUNS = {
    **dict.fromkeys(("she", "she's", "her", "hers", "herself"), "she"),
    **dict.fromkeys(("he", "he's", "him", "his", "himself"), "he"),
}
PARTNER_WORDS = "|".join((*RELATIONS, *PRONOUNS))
# Someone who doesn't live here, or isn't an adult: a pronoun after them is theirs.
SOMEONE_ELSE = (
    r"mom|mum|mother|dad|father|sister|brother|grandma|grandpa|gran|grandmother|grandfather|"
    r"aunt|uncle|cousin|niece|nephew|friend|boss|manager|neighbou?r|teacher|doctor|dentist|"
    r"sitter|babysitter|nanny|baby|kid|son|daughter|toddler"
)
EVERYONE = frozenset(
    {"both", "everyone", "everybody", "all", "all of us", "both of us", "us", "we"}
)
FIRST_PERSON = re.compile(r"\b(?:i|i'm|im|i've|i'd|i'll|me|myself)\b")
SENTENCE_END = re.compile(r"[.!?\n]")


@dataclass(frozen=True)
class Around:
    """Who the speaker's words could mean, beyond the members' names."""

    partners: tuple[Member, ...] = ()
    children: tuple[str, ...] = ()


NOBODY = Around()


class NotOne(ValueError):
    """The words fit nobody here, or more than one: the message says so, for the model."""


def around(store: AccountStore, member: Member) -> Around:
    names = {n for c in store.list_children() for n in (c.name, c.nickname) if n}
    return Around(tuple(store.ties.partners(member)), tuple(sorted(names)))


def _plain(text: str) -> str:
    return text.lower().replace("\u2019", "'")  # phones send a curly apostrophe


def _others(members: Sequence[Member], member: Member) -> list[Member]:
    return [m for m in members if m.id != member.id]


def _fitting(word: str, others: list[Member], beside: Around) -> list[Member]:
    """Everyone "my wife" or "him" could be."""
    here = {m.id for m in others}
    found = [p for p in beside.partners if p.id in here]
    if not found and len(others) == 1:
        found = others
    said = RELATIONS.get(word) or PRONOUNS.get(word, "")
    if len(found) > 1 and said:
        found = [p for p in found if p.pronouns == said]
    return found


def _by_name(said: str, others: list[Member]) -> list[tuple[int, Member]]:
    """(where, who) for each of their names in it, first first."""
    return sorted(
        (
            (found.start(), m)
            for m in others
            if m.name and (found := re.search(rf"\b{re.escape(m.name.lower())}\b", said))
        ),
        key=lambda pair: pair[0],
    )


def _not_here(said: str, beside: Around) -> int:
    """Where a child or someone who doesn't live here is first named; past the end if not."""
    names = "|".join([SOMEONE_ELSE, *(re.escape(c.lower()) for c in beside.children)])
    found = re.search(rf"\b(?:{names})\b", said)
    return found.start() if found else len(said)


def named(
    text: str, member: Member, members: Sequence[Member], beside: Around = NOBODY
) -> Member | None:
    """The one other person the message names: by name, or by "she", "my husband"... when
    that fits one. None when it names nobody else, or it could be more than one."""
    said, others = _plain(text), _others(members, member)
    if by_name := _by_name(said, others):
        return by_name[0][1]
    until = _not_here(said, beside)
    for found in re.finditer(rf"\b(?:{PARTNER_WORDS})\b", said):
        word = found[0]
        if word in PRONOUNS and found.start() > until:
            continue
        fits = _fitting(word, others, beside)
        if len(fits) == 1:
            return fits[0]
    return None


def someone_else(text: str) -> bool:
    """It says "she", "my husband"... of anyone at all."""
    return re.search(rf"\b(?:{PARTNER_WORDS}|they|their|them)\b", _plain(text)) is not None


def about_partner_at(
    text: str, at: int, member: Member, members: Sequence[Member], beside: Around = NOBODY
) -> bool:
    """Whether what's said at `at` (a position in `text`) is about someone else: the
    nearest subject before it in its sentence is theirs rather than the speaker's."""
    said, others = _plain(text), _others(members, member)
    names = [re.escape(m.name.lower()) for m in others if m.name]
    names += [re.escape(c.lower()) for c in beside.children]
    if others or beside.children:  # whoever "she" is, it isn't the speaker
        names.append(PARTNER_WORDS)
    if not names:
        return False
    start = max((m.end() for m in SENTENCE_END.finditer(said, 0, at)), default=0)
    before = said[start:at]
    pattern = re.compile(rf"\b(?:{'|'.join(names)})(?:'s)?\b")
    theirs = max((m.start() for m in pattern.finditer(before)), default=-1)
    mine = max((m.start() for m in FIRST_PERSON.finditer(before)), default=-1)
    return theirs > mine


def about_partner(
    text: str, member: Member, members: Sequence[Member], beside: Around = NOBODY
) -> bool:
    """The whole message is about someone else here: it names them and never says I or me
    ("Erin is at zero energy")."""
    said = FIRST_PERSON.search(_plain(text))
    return named(text, member, members, beside) is not None and not said


NAMES_APART = re.compile(r"\s*(?:,|/|&|\band\b|\bor\b)\s*", re.IGNORECASE)


def people_in(said: str, member: Member, store: AccountStore) -> list[Member] | None:
    """HH6: "Ada and Cal", "me or Ada": two or more of the people here. None for anything
    else, one name that isn't theirs among them included."""
    here = {m.name.lower(): m for m in store.list_members()} | {"me": member, "myself": member}
    parts = [p.lower() for p in NAMES_APART.split(said.strip()) if p]
    if len(parts) < 2 or any(p not in here for p in parts):
        return None
    return list({here[p].id: here[p] for p in parts}.values())


def who_is(said: str, member: Member, store: AccountStore) -> Member:
    """The one a tool's argument means: a name, "me", or "partner", "my wife", "him" when
    that fits one person. NotOne says who there is, so the model asks."""
    word = " ".join(_plain(said).split()).removeprefix("my ")
    if word in ("me", "i", "myself"):
        return member
    members = store.list_members()
    for one in members:
        if word and word in {one.name.lower(), one.name.lower().split()[0], one.nickname.lower()}:
            return one
    others = _others(members, member)
    if word in RELATIONS or word in PRONOUNS or word in ("them", "they"):
        fits = _fitting(word, others, around(store, member))
        if len(fits) == 1:
            return fits[0]
        if len(others) > 1:
            names = or_list([m.name for m in fits or others])
            raise NotOne(f"'{said.strip()}' could be {names} here: ask which they mean")
        raise NotOne("nobody else here uses Themi")
    names = ", ".join(m.name for m in members)
    raise NotOne(f"there's nobody called {said.strip()} in the family ({names})")
