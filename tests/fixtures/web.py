"""Helpers for driving the website over ASGI against the scenario app."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from typing import Any

import httpx
import jinja2
import pytest
from fastapi.templating import Jinja2Templates

from tests.scenarios.harness import Scenario
from themi import clock
from themi.web import HealthSources, create_app, kit
from themi.web.auth import COOKIE_NAME, WebAuth
from themi.web.kit import SiteContext


class CompiledPages(jinja2.BytecodeCache):
    """AR1a: each page template compiled once per test process, not once per app a test
    builds (a fifth of a website test). Jinja keys an entry by the template's path and
    checks it against the source, so an edited template is compiled again."""

    def __init__(self) -> None:
        self.compiled: dict[str, bytes] = {}

    def load_bytecode(self, bucket: jinja2.bccache.Bucket) -> None:
        if found := self.compiled.get(bucket.key):
            bucket.bytecode_from_string(found)

    def dump_bytecode(self, bucket: jinja2.bccache.Bucket) -> None:
        self.compiled[bucket.key] = bucket.bytecode_to_string()


_compiled = CompiledPages()


class _Templates(Jinja2Templates):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.env.bytecode_cache = _compiled


kit.Jinja2Templates = _Templates  # type: ignore[misc]  # this file is a conftest plugin


def web_client(scenario: Scenario, *, secure: bool = False) -> httpx.AsyncClient:
    web = create_app(
        HealthSources(scenario.app.db, None, clock.now()),
        SiteContext(scenario.app, base_url="http://themi.test", secure_cookies=secure),
    )
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=web), base_url="http://themi.test", follow_redirects=False
    )


async def sign_in(scenario: Scenario, client: httpx.AsyncClient, name: str) -> str:
    """Sign `name` in through a login link; returns the page's CSRF token."""
    token = WebAuth(scenario.app.store).create_link_token(scenario.member(name))
    response = await client.post(f"/login/{token}")
    assert response.status_code == 303 and response.headers["location"] == "/"
    home = await client.get("/")
    return csrf_of(home.text)


async def visiting(scenario: Scenario, client: httpx.AsyncClient, name: str, **values: Any) -> str:
    """AP4: `name`'s visit on the frame `client` plays; returns its pages' CSRF token."""
    auth = WebAuth(scenario.app.store)
    values = {"where": "Wall", "key": "wall:1", "back": "/wall", **values}
    token = auth.start_visit(scenario.member(name), **values)
    client.cookies.set(COOKIE_NAME, token, domain="themi.test")
    session = auth.session(token)
    assert session is not None
    return session.csrf_token


def csrf_of(html: str) -> str:
    match = re.search(r'name="csrf" value="([^"]+)"', html)
    assert match, "page has no CSRF field"
    return match.group(1)


async def flash(client: httpx.AsyncClient, path: str) -> str:
    """The page at `path`, for reading the one-off message a POST left."""
    return (await client.get(path)).text


@pytest.fixture
async def site(scenario: Scenario) -> AsyncIterator[httpx.AsyncClient]:
    """A website client for the scenario app, signed out."""
    async with web_client(scenario) as client:
        yield client


def unbold(page: str) -> str:
    """A page's words without the bold (RC10: a recipe's amounts are)."""
    return page.replace("<strong>", "").replace("</strong>", "")


def undo_of(page: str) -> tuple[str, dict[str, str]]:
    """WS1: the Undo toast's form on a page: where it posts and its fields (CSRF included)."""
    toast = page[page.index('class="toast"') :]
    toast = toast[: toast.index("</div>")]
    action = re.search(r'action="([^"]+)"', toast)
    assert action is not None, toast
    return action.group(1), dict(re.findall(r'name="(\w+)" value="([^"]*)"', toast))
