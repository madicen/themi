"""CH1 to CH7: a family with the surfaces a test asks for: Telegram, the website's chat, and
(from the wall's module) the wall."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace

import httpx

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import csrf_of, web_client
from tests.scenarios.harness import Scenario
from themi.standard.web_chat import WebChatChannel, WebChatModule
from themi.web.auth import WebAuth


def with_website(family: SeededFamily, telegram: FakeTelegram) -> Scenario:
    """Telegram and the website's chat, both on."""
    modules = [m for m in family_modules() if m.name != "web_chat"] + [WebChatModule()]
    return Scenario(family, telegram, modules=modules)


def website(s: Scenario) -> WebChatChannel:
    return s.app.services.get(WebChatChannel)


def on_the_website(s: Scenario, name: str) -> list[str]:
    """What Themi has said to them there."""
    member = s.member(name)
    return [m.text for m in website(s).messages(member) if m.direction == "out"]


@asynccontextmanager
async def signed_in(s: Scenario, name: str) -> AsyncIterator[tuple[httpx.AsyncClient, str]]:
    async with web_client(SimpleNamespace(app=s.app)) as site:  # type: ignore[arg-type]
        token = WebAuth(s.app.store).create_link_token(s.member(name))
        assert (await site.post(f"/login/{token}")).status_code == 303
        yield site, csrf_of((await site.get("/")).text)
