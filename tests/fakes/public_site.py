"""Sites on the public internet, faked (IN10a): an httpx transport and a resolver, no sockets.

sites = FakePublicSites()
sites.has("https://school.example/cal.ics", b"BEGIN:VCALENDAR...")
sites.addresses["school.example"] = ["192.168.1.1"]      # what DNS says (default public)
sites.public()                                           # a `themi.public.Public` on the fake
"""

from __future__ import annotations

import httpx

from themi.public import Public

PUBLIC = "93.184.216.34"


class FakePublicSites:
    def __init__(self) -> None:
        self.pages: dict[str, tuple[int, dict[str, str], bytes]] = {}
        self.addresses: dict[str, list[str]] = {}
        self.asked: list[httpx.Request] = []
        self.down = False

    def has(
        self,
        url: str,
        body: bytes = b"",
        *,
        status: int = 200,
        location: str = "",
        headers: dict[str, str] | None = None,
    ) -> None:
        more = {"location": location} if location else {}
        self.pages[url] = (status, {**(headers or {}), **more}, body)

    async def _resolve(self, host: str) -> list[str]:
        return self.addresses.get(host, [PUBLIC])

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        if self.down:
            raise httpx.ConnectError("refused")
        url = str(request.url).replace(request.url.host, request.headers["host"], 1)
        status, headers, body = self.pages.get(url, (404, {}, b""))
        return httpx.Response(status, headers=headers, stream=httpx.ByteStream(body))

    def public(self) -> Public:
        return Public(self._resolve, httpx.MockTransport(self._handle))
