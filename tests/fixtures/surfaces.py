"""CH1 to CH7: a family with the surfaces a test asks for: Telegram, the website's chat, and
(from the wall's module) the wall."""

from __future__ import annotations

import html
import json
import re
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from types import SimpleNamespace

import httpx

from tests.fakes.discord_api import ERIN as ERIN_ON_DISCORD
from tests.fakes.discord_api import TOKEN as DISCORD_TOKEN
from tests.fakes.discord_api import FakeDiscord
from tests.fakes.slack_api import MICHAEL, FakeSlack
from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import csrf_of, web_client
from tests.integration.test_wall_list_views import csrf
from tests.integration.test_wall_screen import frame
from tests.scenarios.harness import Scenario
from tests.scenarios.slack_harness import on_the_fake
from themi.standard.discord import DiscordModule
from themi.standard.slack import SlackModule
from themi.standard.web_chat import WebChatChannel, WebChatModule
from themi.storage.secrets import Secret
from themi.web.auth import WebAuth
from themi_home.wall import WallModule
from themi_home.wall_talk import WallChat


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


# ----- the wall (CH3) ------------------------------------------------------------------------


def with_wall(family: SeededFamily, telegram: FakeTelegram, *surfaces: str) -> Scenario:
    """The wall, and any of "telegram" and "web_chat"."""
    return with_surfaces(family, telegram, *surfaces, "wall")


def with_surfaces(
    family: SeededFamily,
    telegram: FakeTelegram,
    *surfaces: str,
    clients: Mapping[str, Sequence[object]] | None = None,
    slack: FakeSlack | None = None,
    discord: FakeDiscord | None = None,
) -> Scenario:
    """Only the surfaces named: "telegram", "web_chat", "wall", and "slack" and
    "discord" on their fakes."""
    every = family_modules(clients)
    modules = [m for m in every if m.name not in ("telegram", "web_chat", "wall")]
    if "telegram" in surfaces:
        modules += [m for m in every if m.name == "telegram"]
    if "web_chat" in surfaces:
        modules.append(WebChatModule())
    if "slack" in surfaces:
        assert slack is not None
        modules += on_the_fake([SlackModule()], slack)
        family.store.set_identity(family.erin.id, "slack", MICHAEL)
    if "discord" in surfaces:
        assert discord is not None
        modules.append(DiscordModule(Secret(DISCORD_TOKEN), base_url=discord.base_url))
        family.store.set_identity(family.erin.id, "discord", ERIN_ON_DISCORD)
    if "wall" in surfaces:
        modules.append(WallModule())
    s = Scenario(family, telegram, modules=modules)
    if "telegram" not in surfaces:
        del s.app.channel.channels["telegram"]  # the app adds it for the scenario's own API
    return s


def the_wall(s: Scenario) -> WallChat:
    return s.app.services.get(WallChat)


class Frame:
    """The frame on the wall, with Talk open as someone."""

    def __init__(self, s: Scenario, client: httpx.AsyncClient, token: str) -> None:
        self.s = s
        self.client = client
        self.headers = {"X-CSRF-Token": token, "HX-Request": "true"}

    async def talk(self, name: str) -> str:
        """Talk, opened as them: its words, without the tags."""
        who = self.s.member(name).id
        return words((await self.client.get(f"/wall/talk?member={who}")).text)

    async def say(self, name: str, text: str) -> str:
        """What they type, and the sheet once it's answered."""
        who = str(self.s.member(name).id)
        sent = await self.client.post(
            "/wall/talk", data={"member": who, "text": text}, headers=self.headers
        )
        assert sent.status_code == 200
        await the_wall(self.s).settle()
        await self.s.app.outbox.flush()
        return await self.talk(name)

    async def tap(self, name: str, label: str) -> str:
        """A tap on the button of that name, on their sheet: the sheet that comes back."""
        who = str(self.s.member(name).id)
        page = (await self.client.get(f"/wall/talk?member={who}")).text
        for values, said in re.findall(r"hx-vals='([^']*)'[^>]*>([^<]*)</button>", page):
            if html.unescape(said) == label:
                data = {k: str(v) for k, v in json.loads(html.unescape(values)).items()}
                back = await self.client.post("/wall/talk", data=data, headers=self.headers)
                await the_wall(self.s).settle()
                return words(back.text)
        raise AssertionError(f"no {label!r} button on the sheet: {words(page)}")


@asynccontextmanager
async def at_the_wall(s: Scenario) -> AsyncIterator[Frame]:
    async with web_client(s) as client:
        await frame(s, client)
        yield Frame(s, client, await csrf(client))


def words(page: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", page)).split())
