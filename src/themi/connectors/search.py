"""Web search for Themi's lookups (F30d, idea #162): one interface, two backends.

- Tavily (`TAVILY_API_KEY`, the default): 1,000 free credits a month, a basic search is 1
  credit, reading pages 1 credit per 5. No card needed.
- Firecrawl (`FIRECRAWL_API_KEY`): 1,000 free credits a month, a search is 2 credits per
  10 results; it reads a page into clean text. No card needed.

F44a: each says how many credits are left (`credits_left`), for pacing the day's lookups.

`THEMI_SEARCH_BACKEND` picks one; empty uses whichever has a key, Tavily first. Both are
plain HTTP over `httpx`; tests hand in a transport (`tests/fakes/search.py`). What comes
back is outside text: the caller treats it as data, never instructions.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from themi.http import tls
from themi.storage.secrets import Secret
from themi.usage import NO_TALLY, Tally

log = logging.getLogger(__name__)

TAVILY_URL = "https://api.tavily.com"
FIRECRAWL_URL = "https://api.firecrawl.dev"
TIMEOUT = 30.0
MAX_PAGE = 20_000  # characters of a page kept


class SearchError(Exception):
    pass


@dataclass(frozen=True)
class Extracted:
    """PD2: what one extract call read: each page's text by its url, the urls it couldn't
    read, and the credits it used (Tavily's own count when it gave one)."""

    pages: dict[str, str]
    failed: tuple[str, ...]
    credits: int


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    snippet: str


class SearchBackend(Protocol):
    name: str

    async def search(
        self, query: str, count: int = 5, *, deep: bool = False
    ) -> list[SearchResult]: ...

    async def read(self, url: str) -> str: ...

    async def credits_left(self) -> int | None:
        """F44a: the plan's credits left this month, or None when the service won't say."""
        ...


class _Http:
    tally: Tally = NO_TALLY  # UC3: set by the web search module

    def __init__(
        self, key: Secret, base_url: str, transport: httpx.AsyncBaseTransport | None
    ) -> None:
        self._key = key
        self._base = base_url.rstrip("/")
        self._transport = transport

    async def _post(self, path: str, body: dict[str, Any]) -> Any:
        return await self._send("POST", path, body)

    async def _get(self, path: str) -> Any:
        return await self._send("GET", path, None)

    async def _send(self, method: str, path: str, body: dict[str, Any] | None) -> Any:
        headers = {"Authorization": f"Bearer {self._key.reveal()}"}
        try:
            async with httpx.AsyncClient(
                timeout=TIMEOUT, transport=self._transport, verify=tls()
            ) as client:
                response = await client.request(
                    method, f"{self._base}{path}", json=body, headers=headers
                )
        except httpx.HTTPError as exc:
            raise SearchError(f"couldn't reach the search service ({type(exc).__name__})") from exc
        self.tally(response.status_code)
        if response.status_code in (401, 403):
            raise SearchError("the search service turned the key down")
        if response.status_code == 429 or response.status_code == 432:
            raise SearchError("the search service's limit is used up for now")
        if response.status_code >= 400:
            raise SearchError(f"the search service answered {response.status_code}")
        try:
            return response.json()
        except ValueError as exc:
            raise SearchError("the search service's answer wasn't readable") from exc

    async def _credits(self, path: str, read: Any) -> int | None:
        """F44a: `read` takes the answer to the credits left; any trouble is None."""
        try:
            left = read(await self._get(path))
        except (SearchError, AttributeError, KeyError, TypeError, ValueError) as exc:
            log.info("%s didn't say its credits left (%s)", type(self).__name__, exc)
            return None
        return max(int(left), 0) if left is not None else None


class TavilySearch(_Http):
    name = "Tavily"

    def __init__(
        self, key: Secret, *, base_url: str = TAVILY_URL,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:  # fmt: skip
        super().__init__(key, base_url, transport)

    async def search(self, query: str, count: int = 5, *, deep: bool = False) -> list[SearchResult]:
        """`deep`: Tavily's advanced depth (2 credits), when a basic search missed (F31c)."""
        if deep:
            self.tally()  # UC3: the second credit
        body = await self._post(
            "/search",
            {
                "query": query,
                "max_results": count,
                "search_depth": "advanced" if deep else "basic",
            },
        )
        return [
            SearchResult(str(r.get("title", "")), str(r.get("url", "")), str(r.get("content", "")))
            for r in (body.get("results") or [])
            if isinstance(r, dict) and r.get("url")
        ][:count]

    async def read(self, url: str) -> str:
        body = await self._post("/extract", {"urls": [url]})
        for r in body.get("results") or []:
            if isinstance(r, dict) and r.get("raw_content"):
                return str(r["raw_content"])[:MAX_PAGE]
        # Some sites refuse the fetch ("Failed to fetch url"); another result may read fine.
        raise SearchError("that site wouldn't let the page be read; another result may work")

    async def extract(self, urls: list[str], *, render: bool = True) -> Extracted:
        """PD2: read up to 5 pages in one call; `render` runs their scripts (advanced depth,
        2 credits for each 5 read; basic is 1). A page that fails costs nothing."""
        urls = urls[:5]
        body = await self._post(
            "/extract",
            {
                "urls": urls,
                "extract_depth": "advanced" if render else "basic",
                "include_usage": True,
            },
        )
        pages = {
            str(r["url"]): str(r["raw_content"])[:MAX_PAGE]
            for r in body.get("results") or []
            if isinstance(r, dict) and r.get("url") and r.get("raw_content")
        }
        failed = tuple(u for u in urls if u not in pages)
        usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
        try:
            credits = int(usage.get("credits"))  # type: ignore[union-attr, arg-type]
        except (TypeError, ValueError):
            credits = (2 if render else 1) if pages else 0
        return Extracted(pages, failed, credits)

    async def credits_left(self) -> int | None:
        """GET /usage: the account's plan limit less what it used (a null limit: None)."""

        def read(body: Any) -> int | None:
            account = body["account"]
            limit, used = account.get("plan_limit"), account.get("plan_usage") or 0
            return None if limit is None else int(limit) - int(used)

        return await self._credits("/usage", read)


class FirecrawlSearch(_Http):
    name = "Firecrawl"

    def __init__(
        self, key: Secret, *, base_url: str = FIRECRAWL_URL,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:  # fmt: skip
        super().__init__(key, base_url, transport)

    async def search(self, query: str, count: int = 5, *, deep: bool = False) -> list[SearchResult]:
        """`deep`: ten results instead (2 credits), when a first search missed (F31c)."""
        limit = max(count, 10) if deep else count
        body = await self._post("/v2/search", {"query": query, "limit": limit})
        data = body.get("data")
        items = data.get("web", []) if isinstance(data, dict) else data or []  # v2, or v1
        return [
            SearchResult(
                str(r.get("title", "")), str(r.get("url", "")), str(r.get("description", ""))
            )
            for r in items
            if isinstance(r, dict) and r.get("url")
        ][:limit]

    async def read(self, url: str) -> str:
        body = await self._post("/v2/scrape", {"url": url, "formats": ["markdown"]})
        data = body.get("data") or {}
        text = data.get("markdown") if isinstance(data, dict) else None
        if not text:
            raise SearchError("that site wouldn't let the page be read; another result may work")
        return str(text)[:MAX_PAGE]

    async def credits_left(self) -> int | None:
        """GET /v2/team/credit-usage: the team's remaining credits."""
        return await self._credits(
            "/v2/team/credit-usage", lambda body: body["data"]["remainingCredits"]
        )


def choose(
    backend: str, tavily_key: Secret | None, firecrawl_key: Secret | None
) -> SearchBackend | None:
    """The configured backend, or None when there's no key for it."""
    wanted = backend.strip().lower()
    if wanted == "firecrawl" or (not wanted and tavily_key is None):
        return FirecrawlSearch(firecrawl_key) if firecrawl_key else None
    return TavilySearch(tavily_key) if tavily_key else None
