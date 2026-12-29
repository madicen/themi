"""Fetching an address someone typed (IN10a): only from the public internet.

A link can name a computer inside the house (the router's page, another service), directly or
by sending Themi on there, and what it answers would end up in front of whoever pasted it. So
each address is looked up first, one at home is refused, and the connection goes to the address
that was checked: a name can't answer differently the second time. Every redirect is checked the
same way.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

from themi.http import tls

TIMEOUT = httpx.Timeout(20)
WHOLE = 60.0  # seconds for all of it, however slowly it arrives
REDIRECTS = 5
AGENT = "Mozilla/5.0 (compatible)"

Resolver = Callable[[str], Awaitable[list[str]]]


class Refused(Exception):
    """It wasn't fetched: an address, a size or an answer that isn't taken."""


class NotPublic(Refused):
    """It's an address at home, or leads to one."""


class TooBig(Refused):
    pass


class Answered(Refused):
    """The site answered, with an error."""

    def __init__(self, status: int) -> None:
        super().__init__(f"the site answered {status}")
        self.status = status


def _none() -> Collection[str]:
    return ()


@dataclass(frozen=True)
class Public:
    """How addresses are looked up and reached: the tests give their own."""

    resolver: Resolver
    transport: httpx.AsyncBaseTransport | None = None
    allowed: Callable[[], Collection[str]] = _none  # names at home an admin said yes to (IN9a)

    async def get(self, url: str, *, most: int) -> bytes:
        """What's there, up to `most` bytes. Raises `Refused` or an `httpx.HTTPError`. None
        of its errors say the address, which is often the only secret there is."""
        try:
            async with asyncio.timeout(WHOLE):
                return await self._get(url, most)
        except TimeoutError:
            raise httpx.ReadTimeout("it took too long") from None

    async def _get(self, url: str, most: int) -> bytes:
        async with httpx.AsyncClient(
            timeout=TIMEOUT,
            transport=self.transport,
            verify=tls(),
            trust_env=False,
            headers={"User-Agent": AGENT, "Accept-Encoding": "identity"},
        ) as client:
            for _ in range(REDIRECTS + 1):
                where, host, name = await self.checked(url)
                async with client.stream(
                    "GET", where, headers={"Host": host}, extensions={"sni_hostname": name}
                ) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        onward = urljoin(url, response.headers.get("location", ""))
                        if url.startswith("https:") and not onward.startswith("https:"):
                            raise Refused("it leads to an address that isn't encrypted")
                        url = onward
                        continue
                    if response.status_code != 200:
                        raise Answered(response.status_code)
                    if response.headers.get("content-encoding", "identity") != "identity":
                        raise Refused("it's compressed")  # a small file can unpack to a huge one
                    body = bytearray()
                    async for chunk in response.aiter_raw():
                        body += chunk
                        if len(body) > most:
                            raise TooBig(f"more than {most} bytes")
                    return bytes(body)
        raise Refused("it leads on and on")

    async def checked(self, url: str) -> tuple[httpx.URL, str, str]:
        """The address to connect to, the `Host` to ask for, and the name on its certificate."""
        try:
            parts = urlsplit(url)
            port, name = parts.port, parts.hostname
            if parts.scheme not in ("http", "https") or not name:
                raise Refused("only http and https links are read")
            asked = httpx.URL(url)
        except (ValueError, httpx.InvalidURL):
            raise Refused("that isn't a web address") from None
        try:
            addresses = [str(ipaddress.ip_address(name))]
        except ValueError:
            try:
                addresses = await self.resolver(name)
            except OSError:
                raise httpx.ConnectError("its name didn't resolve") from None
        if not addresses or not (are_public(addresses) or name in self.allowed()):
            raise NotPublic("it isn't on the public internet")
        shown = f"[{name}]" if ":" in name else name
        return (
            asked.copy_with(host=addresses[0]),
            f"{shown}:{port}" if port is not None else shown,
            name,
        )


async def resolve(host: str) -> list[str]:
    """Every address a host name has."""
    infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


def are_public(addresses: list[str]) -> bool:
    """Whether all of them are on the public internet."""
    try:
        found = [ipaddress.ip_address(a) for a in addresses]
    except ValueError:
        return False
    return bool(found) and all(_public(a) for a in found)


def _public(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if address.is_multicast or not address.is_global:
        return False
    if isinstance(address, ipaddress.IPv6Address):  # an IPv4 address inside it is what counts
        inside = address.ipv4_mapped or address.sixtofour
        if inside is None and address in NAT64:
            inside = ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
        return inside is None or _public(inside)
    return True


NAT64 = ipaddress.ip_network("64:ff9b::/96")
