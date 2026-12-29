"""MP11: what the Modules page's Browse puts forward, and what turning a module on takes.

Two shelves, filled from the manifests and from what's on (or coming on at the restart) and
nothing else: never from anything about a person. Their order is fixed, so the same Themi
always shows the same ones.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Mapping
from typing import TYPE_CHECKING

from themi.modules.groups import AI, BEHIND_THE_SCENES, group_of, starter
from themi.modules.hubs import needs_of
from themi.modules.settings import fields

if TYPE_CHECKING:
    from themi.modules.base import Module

SHELF = 4  # modules on a shelf
FROM_A_GROUP = 2  # of "Ready when you are", so one group doesn't fill it

Known = Mapping[str, "type[Module]"]


def needs_settings(cls: type[Module]) -> bool:
    """It can't start until someone fills something in."""
    return cls.settings is not None and any(f.required for f in fields(cls.settings))


def to_set_up(cls: type[Module]) -> str:
    """What it asks for first, in a few words; empty when it needs nothing."""
    asks = [cls.needs_accounts.asks] if cls.needs_accounts is not None else []
    if needs_settings(cls):
        asks.append("a setting or two")
    words = " and ".join(asks)
    return words[:1].upper() + words[1:]


def comes_with(name: str, known: Known, on: Collection[str]) -> list[str]:
    """What's off and would be turned on with it, what it builds on first."""
    out: list[str] = []

    def visit(n: str) -> None:
        for r in needs_of(n, known, on):
            if r in known and r not in on and r not in out and r != name:
                visit(r)
                out.append(r)

    visit(name)
    return list(dict.fromkeys(out))


def _could_be_next(known: Known, on: Collection[str]) -> list[str]:
    """Off, with everything it requires on."""
    return [
        n for n, c in known.items() if n not in on and all(r in on for r in needs_of(n, known, on))
    ]


def _title(cls: type[Module]) -> str:
    return (cls.title or cls.name).lower()


def ready(known: Known, on: Collection[str]) -> list[str]:
    """ "Ready when you are": they'd work with what's on already, with no account and
    nothing to fill in. Each group's starter modules first, in the page's order."""
    starters = {n for g in {group_of(c).id: group_of(c) for c in known.values()}.values()
                for n in starter(g, known)}  # fmt: skip

    def fits(cls: type[Module]) -> bool:
        return (
            not to_set_up(cls)
            and not cls.cost.startswith("Paid")
            and group_of(cls).id not in (AI.id, BEHIND_THE_SCENES.id)
        )

    out: list[str] = []
    used: Counter[str] = Counter()
    names = [n for n in _could_be_next(known, on) if fits(known[n])]
    for n in sorted(
        names, key=lambda n: (n not in starters, group_of(known[n]).order, _title(known[n]))
    ):
        group = group_of(known[n]).id
        if used[group] < FROM_A_GROUP and len(out) < SHELF:
            used[group] += 1
            out.append(n)
    return out


def if_you_have(known: Known, on: Collection[str]) -> list[str]:
    """ "If you have one of these": they need an account or a setting first. Devices come
    first (`ModuleGroup.devices`)."""
    names = [n for n in _could_be_next(known, on) if to_set_up(known[n])]
    names.sort(
        key=lambda n: (
            not group_of(known[n]).devices,
            group_of(known[n]).order,
            _title(known[n]),
        )
    )
    return names[:SHELF]
