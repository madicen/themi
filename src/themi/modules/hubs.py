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
    """The modules that provide for `hub`, the usual one first; none when it isn't a hub."""
    found = [n for n, cls in known.items() if cls.provides == hub]
    return sorted(found, key=lambda n: not known[n].usual)


def services_for(name: str, hub: str, known: Known) -> list[str]:
    """IN9c: the services of `hub` that do for `name`: only those that can be written to,
    when it writes. None when `hub` isn't one."""
    found = services(hub, known)
    if name in known and hub in known[name].writes:
        return [n for n in found if not known[n].reads_only]
    return found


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


def with_split(
    names: Iterable[str], known: Known, named: Collection[str] = (), removed: Collection[str] = ()
) -> list[str]:
    """IN9c: a list of modules saved before one was split in two, as it's meant now. The new
    module (`Module.split_from`) comes with the one it was part of, before it, when what it
    needs is there too, and goes when that's removed. `named`: what the list says itself, on
    or off, which stands."""
    out = list(names)
    for name, cls in known.items():
        whole = cls.split_from
        if not whole or name in named:
            continue
        if whole in removed:
            out = [n for n in out if n != name]
        elif whole in out and name not in out and all(n in out for n in needs_of(name, known)):
            out.insert(out.index(whole), name)
    return out


def needs_of(name: str, known: Known, on: Collection[str] = ()) -> list[str]:
    """What `name` requires, as a person would turn it on: for a hub, the first of its
    services that's in `on`, else the first there is."""
    out: list[str] = []
    for need in known[name].requires:
        choice = services_for(name, need, known)
        if name in choice:
            continue  # a service requires its own hub, which comes with it
        out.append(next((n for n in choice if n in on), choice[0]) if choice else need)
    return list(dict.fromkeys(out))
