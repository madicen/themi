"""TP1 to TP3: what Themi contacts outside the home, and Private, which keeps it from it.

A module says what it contacts itself (`Module.outside`). What the core contacts, with any
modules on or none, is `CORE`. With Private on:

- modules that must go outside aren't loaded (TP2, `keeps_off`);
- `Home` says whether an address is at home, for an AI server, a backup, another Themi;
- one thing still goes: a notification for a phone whose owner turned them on (AP8b), which
  is encrypted, and only that (`guard.letting_out`);
- the `guard` is under everything, for what a declaration missed: a Python audit hook that
  refuses a connection, or the lookup of a name, that isn't home.

At home: this machine, private and link-local addresses, and a tailnet's (100.64.0.0/10).

What the guard can't see: a library that connects from its own C code (`curl_cffi`, which
only CatGenie uses, and Private keeps that off), other programs Themi would start, and
anything a proxy or server at home passes on.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import socket
import sys
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from ipaddress import IPv6Address, ip_address, ip_network
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from themi.modules.base import Module

log = logging.getLogger(__name__)

TAILNET = ip_network("100.64.0.0/10")
# Names that only a home network, this machine or a tailnet gives out
HOME_ENDINGS = (
    ".local", ".lan", ".home", ".home.arpa", ".internal", ".localdomain", ".localhost", ".ts.net",
)  # fmt: skip
PRIVATE_ON = "Private is on, so nothing goes outside your home"


def keeps_off(cls: type[Module]) -> bool:
    """TP2: whether Private keeps this module off for what it contacts itself. One that goes
    outside for only a part of what it does stays on, and one whose address decides."""
    return cls.outside is not None and cls.outside.when == "always"


def why_off(cls: type[Module]) -> str:
    return f"it contacts {cls.outside.who}" if cls.outside is not None else ""


@dataclass(frozen=True)
class CorePart:
    name: str  # "Backups"
    who: str  # what it contacts, in words
    files: tuple[str, ...]  # the code that does, under src/ (a folder ends with "/")


CORE = (
    CorePart("Backups", "the S3-compatible storage they're set to go to", ("themi/backup/s3.py",)),
    CorePart(
        "Moving accounts",
        "the other Themi",
        (
            "themi/migration/pairing.py",
            "themi/migration/cancel.py",
            "themi/migration/family_link.py",
        ),
    ),
    # `themi init` checks the bot token it's given
    CorePart("The command line's setup", "Telegram, to check a bot token", ("themi/cli.py",)),
)


# ----- what's at home -----------------------------------------------------------------------


def home_address(host: str) -> bool | None:
    """Whether an IP address is at home; None when `host` isn't an address but a name."""
    try:
        address = ip_address(host.split("%")[0].strip("[]"))
    except ValueError:
        return None
    if isinstance(address, IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    if address.is_loopback or address.is_link_local or address.is_unspecified:
        return True
    if address.version == 4:
        return any(address in net for net in _PRIVATE_4) or address in TAILNET
    return address in _PRIVATE_6


# Not `is_private`, which also has ranges nobody's home uses (documentation, benchmarks)
_PRIVATE_4 = tuple(ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
_PRIVATE_6 = ip_network("fc00::/7")


def home_name(host: str) -> bool:
    """A name that can only be at home: one word (a computer, a container), or `.local`."""
    name = host.lower().rstrip(".")
    return "." not in name or name.endswith(HOME_ENDINGS)


Lookup = Callable[[str], Iterable[str]]


def _addresses(host: str) -> list[str]:
    return [str(found[4][0]) for found in socket.getaddrinfo(host, None)]


class Home:
    """Whether servers are at home. A name that might not be (ai.example.org, pointed at a
    computer in the house) is looked up once, by `learn`, and remembered while Themi runs;
    the guard still checks each connection, since a name can come to point elsewhere."""

    def __init__(self, lookup: Lookup | None = None) -> None:
        self._lookup = lookup or _addresses
        self._names: dict[str, bool] = {}

    def is_home(self, url: str | None) -> bool | None:
        """None when it's a name nobody has looked up."""
        host = host_of(url or "")
        if not host:
            return False
        known = home_address(host)
        if known is not None:
            return known
        return True if home_name(host) else self._names.get(host)

    async def learn(self, *urls: str | None) -> None:
        for url in urls:
            if url and self.is_home(url) is None:
                await asyncio.to_thread(self._look_up, host_of(url))

    async def check(self, url: str | None) -> bool:
        await self.learn(url)
        return bool(self.is_home(url))

    def _look_up(self, host: str) -> None:
        with guard.allowing(host):
            try:
                found = [home_address(a) for a in self._lookup(host)]
            except OSError:
                return  # nothing learned: asked again next time
        self._names[host] = bool(found) and all(found)
        if self._names[host]:
            guard.names.add(host)


def host_of(url: str) -> str:
    try:
        return (urlsplit(url if "//" in url else f"//{url}").hostname or "").lower()
    except ValueError:
        return ""


# ----- the guard ----------------------------------------------------------------------------


class KeptHome(ConnectionRefusedError):
    """Private stopped a connection. An OSError, so every library says it couldn't connect."""


class Guard:
    """Refuses connections and name lookups outside the home while it's on. Python can't take
    an audit hook away again, so there's one, and it does nothing while the guard is off."""

    CONNECTS = frozenset({"socket.connect", "socket.sendto", "socket.sendmsg"})
    LOOKUPS = frozenset({"socket.getaddrinfo", "socket.gethostbyname"})

    def __init__(self) -> None:
        self.on = False
        self.names: set[str] = set()  # found to be at home, though they don't look it
        self._hooked = False
        self._permit = threading.local()
        self._said: set[tuple[str, str]] = set()

    def start(self) -> None:
        self.on = True
        if not self._hooked:
            self._hooked = True
            sys.addaudithook(self._hook)

    def stop(self) -> None:
        self.on = False
        self.names.clear()
        self._said.clear()

    def allowing(self, host: str) -> _Allowing:
        """Lets this thread look one name up, to see where it points."""
        return _Allowing(self._permit, host)

    def letting_out(self, host: str) -> _Allowing:
        """AP8b: lets this thread look `host` up and connect to it, for a notification
        someone turned on. The thread must do nothing else meanwhile."""
        return _Allowing(self._permit, host, out=True)

    def _hook(self, event: str, args: tuple[Any, ...]) -> None:
        if not self.on:
            return
        if event in self.CONNECTS:
            address = args[1] if len(args) > 1 else None
            if isinstance(address, tuple) and address:
                self._address(_text(address[0]))
        elif event in self.LOOKUPS and args and args[0]:
            self._name(_text(args[0]))

    def _address(self, host: str) -> None:
        known = home_address(host)
        if known is None:  # a name, which the system would look up as it connects
            self._name(host)
        elif not known and not getattr(self._permit, "out", False):
            self._refuse(host)

    def _name(self, host: str) -> None:
        known = home_address(host)
        if known is None:
            host = host.lower()
            permitted = getattr(self._permit, "host", None) == host
            known = home_name(host) or host in self.names or permitted
        if not known:
            self._refuse(host)

    def _refuse(self, host: str) -> None:
        part = _asked_by()
        if (part, host) not in self._said:  # once: a job may try every minute
            self._said.add((part, host))
            log.warning("Private stopped %s from contacting %s", part, host)
        raise KeptHome(f"{PRIVATE_ON} ({host} is outside)")


class _Allowing:
    def __init__(self, permit: threading.local, host: str, *, out: bool = False) -> None:
        self._permit, self._host, self._out = permit, host, out

    def __enter__(self) -> None:
        self._permit.host, self._permit.out = self._host, self._out

    def __exit__(self, *_: object) -> None:
        self._permit.host, self._permit.out = None, False


def _text(host: Any) -> str:
    return host.decode("ascii", "replace") if isinstance(host, bytes | bytearray) else str(host)


def _asked_by() -> str:
    """The part of Themi a connection is for: the nearest of its own files. A lookup made in
    another thread has none, and the library's name does."""
    frame = inspect.currentframe()
    outer = ""
    while frame is not None:
        name = str(frame.f_globals.get("__name__", ""))
        if name.startswith("themi") and name != __name__:
            return name
        if name.split(".")[0] not in ("themi", "socket", "asyncio", "threading", "concurrent"):
            outer = outer or name
        frame = frame.f_back
    return outer or "something"


guard = Guard()
