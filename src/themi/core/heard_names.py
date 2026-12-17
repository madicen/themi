"""F101m: the names a voice note may say, as this household spells them.

Michael, 2026-12-16: "When doing audio transcription, Themi always decides that my wife Erin is
Aaron." The transcriber was sent the sound and nothing else, so a name came back in its
commonest spelling. It's now told the household's own: the people, what they're called at home,
the linked devices and the places this person can see.

It still slips now and then, so `as_this_household_says` writes a name that sounds like one
person's here as theirs, unless the household has an Aaron too, or has told Themi of one ("Aaron is
my coworker").
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from themi.accounts import Member
from themi.ai.name_sounds import alikes
from themi.core import keys

if TYPE_CHECKING:
    from themi.core.services import Services

MOST = 40  # people first: the rest only as there's room


def names_to_hear(services: Services, member: Member) -> tuple[str, ...]:
    store = services.store
    said: list[str] = []
    for person in (*store.list_members(), *store.list_children()):
        said += [person.name, person.nickname]
    said += [device.name for device in store.list_devices()]
    memory = services.maybe(keys.memory)
    if memory is not None:
        said += [place.name for place in memory.places.visible(member)]
    found: dict[str, str] = {}
    for name in said:
        name = " ".join(name.split())
        if name:
            found.setdefault(name.casefold(), name)
    return tuple(found.values())[:MOST]


def as_this_household_says(services: Services, member: Member, heard: str) -> str:
    store = services.store
    people = [n for p in (*store.list_members(), *store.list_children())
              for n in (p.name, p.nickname) if n]  # fmt: skip
    ours = {n.casefold() for n in people}
    theirs: dict[str, set[str]] = {}
    for name in people:
        for other in alikes(name):
            if other.casefold() not in ours:
                theirs.setdefault(other, set()).add(name)
    memory = services.maybe(keys.memory)
    for other, names in theirs.items():
        word = re.compile(rf"\b{re.escape(other)}\b")
        if len(names) > 1 or not word.search(heard):
            continue
        told = memory.lookup(member, other) if memory is not None else []
        if any(word.search(f"{fact.subject} {fact.fact} {fact.keywords}") for fact in told):
            continue
        heard = word.sub(next(iter(names)), heard)
    return heard


__all__ = ["as_this_household_says", "names_to_hear"]
