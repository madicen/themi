"""A fake set of tracking pages for PD2, and the name lookups behind them. No network.

    pages = FakePages()
    pages.serve("https://track.flexport.com/UUS...", "uniuni_flexport.html")
    pages.redirect("https://t.example/x", "https://track.flexport.com/UUS...")
    pages.host("evil.example", "10.0.0.5")           # a private address: refused
    ParcelPages(deliveries, transport=pages.transport, resolver=pages.resolve)

Every host resolves to a public documentation-free address unless `host` says otherwise.
`fixture` names a file in `tests/fixtures/tracking_pages/` (see its README).
"""

from __future__ import annotations

from pathlib import Path

import httpx

FIXTURES = Path(__file__).parents[1] / "fixtures" / "tracking_pages"
PUBLIC = "93.184.216.34"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class FakePages:
    def __init__(self) -> None:
        self.pages: dict[str, tuple[int, str, str, dict[str, str]]] = {}
        self.addresses: dict[str, list[str]] = {}
        self.fetched: list[str] = []
        self.resolved: list[str] = []
        self.transport = httpx.MockTransport(self._handle)

    def serve(self, url: str, name: str, *, kind: str = "text/html") -> None:
        self.pages[url] = (200, fixture(name), kind, {})

    def text(self, url: str, body: str, *, kind: str = "text/html", status: int = 200) -> None:
        self.pages[url] = (status, body, kind, {})

    def redirect(self, url: str, to: str) -> None:
        self.pages[url] = (302, "", "text/html", {"location": to})

    def host(self, name: str, *addresses: str) -> None:
        self.addresses[name] = list(addresses)

    async def resolve(self, host: str) -> list[str]:
        self.resolved.append(host)
        return self.addresses.get(host, [PUBLIC])

    def _handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.fetched.append(url)
        if url not in self.pages:
            return httpx.Response(404, text="not here")
        status, body, kind, headers = self.pages[url]
        return httpx.Response(
            status, content=body.encode(), headers={"content-type": kind, **headers}
        )
