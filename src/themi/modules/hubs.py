"""IN3b: a hub is a module that others plug a service into: mail, with Gmail behind it.

A service says which hub it `provides` for ("mail"), and what reads through the hub requires
the hub, not a service. A hub has no switch: it's on whenever one of its services is, so no
list of modules, page or template names it. Where something needs a hub, what a person would
turn on for it is one of its services.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from themi.modules.base import Module

    Known = Mapping[str, type[Module]]


def services(hub: str, known: Known) -> list[str]:
    """The modules that provide for `hub`; none when it isn't a hub."""
    return [n for n, cls in known.items() if cls.provides == hub]


def hubs(known: Known) -> set[str]:
    return {cls.provides for cls in known.values() if cls.provides}


def switchable(known: Known) -> dict[str, type[Module]]:
    """The modules a person can turn on and off: all but the hubs."""
    hidden = hubs(known)
    return {n: cls for n, cls in known.items() if n not in hidden}


def with_hubs(names: Iterable[str], known: Known) -> list[str]:
    """`names` with the hub of each service among them, before the first of its services."""
    out: list[str] = []
    for name in names:
        hub = known[name].provides if name in known else ""
        if hub and hub in known and hub not in out:
            out.append(hub)
        if name not in out:
            out.append(name)
    return out


def needs_of(name: str, known: Known, on: Collection[str] = ()) -> list[str]:
    """What `name` requires, as a person would turn it on: for a hub, the first of its
    services that's in `on`, else the first there is."""
    out: list[str] = []
    for need in known[name].requires:
        choice = services(need, known)
        if name in choice:
            continue  # a service requires its own hub, which comes with it
        out.append(next((n for n in choice if n in on), choice[0]) if choice else need)
    return list(dict.fromkeys(out))
