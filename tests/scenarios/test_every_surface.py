"""CH7: the same day on every surface, each one alone and with all the others on: Telegram,
the website's chat, the wall, Slack and Discord. Starts Wednesday 21 October 2026, 9 am,
Los Angeles.

A new surface joins by adding a `Person` to PEOPLE, and its module to `with_surfaces`."""

from __future__ import annotations

import html
import re
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlsplit

import pytest

from tests.fakes.discord_api import ERIN as ERIN_ON_DISCORD
from tests.fakes.discord_api import FakeDiscord, shown
from tests.fakes.gcal_api import FakeGcal
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.slack_api import MICHAEL, FakeSlack
from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import connector_options
from tests.fixtures.family import SeededFamily
from tests.fixtures.surfaces import (
    at_the_wall,
    signed_in,
    the_wall,
    website,
    with_surfaces,
    words,
)
from tests.scenarios.harness import Scenario
from tests.scenarios.test_things_to_buy import on_it
from tests.scenarios.test_triage import ERIN
from themi.channels.discord import DiscordChannel
from themi.channels.slack import SlackChannel
from themi.core import keys

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40


class Person:
    """Erin on one surface, using what a person has there: what she types and presses, and
    what she can read."""

    name = ""

    def __init__(self, s: Scenario) -> None:
        self.s = s

    @asynccontextmanager
    async def here(self) -> AsyncIterator[None]:
        """At it: the page open, the frame paired."""
        yield

    async def say(self, text: str) -> None:
        raise NotImplementedError

    async def voice(self, audio: bytes) -> None:
        raise NotImplementedError

    async def picture(self, data: bytes, text: str) -> None:
        raise NotImplementedError

    async def tap(self, label: str) -> None:
        raise NotImplementedError

    async def reads(self) -> str:
        """What she can see there now."""
        raise NotImplementedError


class OnTelegram(Person):
    name = "telegram"

    async def say(self, text: str) -> None:
        await self.s.say("Erin", text)

    async def voice(self, audio: bytes) -> None:
        await self.s.voice("Erin", audio)

    async def picture(self, data: bytes, text: str) -> None:
        await self.s.picture("Erin", data, caption=text)

    async def tap(self, label: str) -> None:
        await self.s.tap("Erin", label)

    async def reads(self) -> str:
        return "\n".join(self.s.inbox("Erin") + [e["text"] for e in self.s.edits("Erin")])


class OnTheWebsite(Person):
    name = "web_chat"

    @asynccontextmanager
    async def here(self) -> AsyncIterator[None]:
        async with signed_in(self.s, "Erin") as (self.site, self.csrf):
            await self.site.get("/chat")
            yield

    async def _done(self, sent: Any) -> None:
        assert sent.status_code in (200, 303)
        await website(self.s).settle()
        await self.s.app.outbox.flush()

    async def say(self, text: str) -> None:
        await self._done(await self.site.post("/chat", data={"csrf": self.csrf, "text": text}))

    async def voice(self, audio: bytes) -> None:
        files = {"audio": ("clip.webm", audio, "audio/webm")}
        await self._done(await self.site.post("/chat/say", data={"csrf": self.csrf}, files=files))

    async def picture(self, data: bytes, text: str) -> None:
        files = {"pictures": ("fridge.png", data, "image/png")}
        await self._done(
            await self.site.post("/chat", data={"csrf": self.csrf, "text": text}, files=files)
        )

    async def tap(self, label: str) -> None:
        page = (await self.site.get("/chat")).text
        forms = re.findall(r'<form[^>]*action="(/chat/\d+/\d+)"(.*?)</form>', page, re.S)
        for action, inside in reversed(forms):
            if label in words(inside):
                await self._done(await self.site.post(action, data={"csrf": self.csrf}))
                return
        raise AssertionError(f"no {label!r} button on the page: {words(page)}")

    async def reads(self) -> str:
        return words((await self.site.get("/chat")).text)


class AtTheWall(Person):
    name = "wall"

    @asynccontextmanager
    async def here(self) -> AsyncIterator[None]:
        async with at_the_wall(self.s) as self.frame:
            await self.frame.talk("Erin")
            yield

    async def say(self, text: str) -> None:
        await self.frame.say("Erin", text)

    async def _sent(self, path: str, files: dict[str, Any], **data: str) -> None:
        data["member"] = str(self.s.member("Erin").id)
        client, headers = self.frame.client, self.frame.headers
        sent = await client.post(path, data=data, files=files, headers=headers)
        assert sent.status_code == 200
        await the_wall(self.s).settle()
        await self.s.app.outbox.flush()

    async def voice(self, audio: bytes) -> None:
        await self._sent("/wall/say", {"audio": ("clip.webm", audio, "audio/webm")})

    async def picture(self, data: bytes, text: str) -> None:
        await self._sent("/wall/show", {"pictures": ("p.jpg", data, "image/jpeg")}, text=text)

    async def tap(self, label: str) -> None:
        await self.frame.tap("Erin", label)

    async def reads(self) -> str:
        return await self.frame.talk("Erin")


class OnSlack(Person):
    name = "slack"
    slack: FakeSlack

    @property
    def channel(self) -> SlackChannel:
        return self.s.app.services.get(SlackChannel)

    async def say(self, text: str) -> None:
        await self.channel.dispatch(self.slack.dm(MICHAEL, text))

    async def voice(self, audio: bytes) -> None:
        clip = self.slack.add_file(
            audio, "audio/webm", "clip.webm", subtype="slack_audio", duration_ms=4000
        )
        await self.channel.dispatch(self.slack.dm(MICHAEL, "", files=[clip]))

    async def picture(self, data: bytes, text: str) -> None:
        shown = self.slack.add_file(data, "image/png", "fridge.png")
        await self.channel.dispatch(self.slack.dm(MICHAEL, text, files=[shown]))

    async def tap(self, label: str) -> None:
        for params in reversed(self.slack.posts(MICHAEL)):
            for button in self.slack.buttons(params):
                if button["text"]["text"] == label and button.get("value"):
                    number = self.s.app.db.scalar(
                        "SELECT message_id FROM callback_tokens WHERE token = ?",
                        (button["value"],),
                    )
                    _, ts = self.channel.where(int(number)) or ("", "")
                    await self.channel.dispatch(self.slack.tap(MICHAEL, button["value"], ts))
                    return
        raise AssertionError(f"no {label!r} button was sent")

    async def reads(self) -> str:
        edits = [str(e.get("text", "")) for e in self.slack.calls("chat.update")]
        return html.unescape("\n".join(self.slack.texts(MICHAEL) + edits))


class OnDiscord(Person):
    name = "discord"
    discord: FakeDiscord

    @property
    def channel(self) -> DiscordChannel:
        return self.s.app.services.get(DiscordChannel)

    async def say(self, text: str) -> None:
        await self.channel.dispatch("MESSAGE_CREATE", self.discord.dm(ERIN_ON_DISCORD, text))

    async def voice(self, audio: bytes) -> None:
        clip = self.discord.add_file(audio, "audio/ogg", duration_secs=4.2)
        said = self.discord.dm(ERIN_ON_DISCORD, "", files=[clip])
        await self.channel.dispatch("MESSAGE_CREATE", said)

    async def picture(self, data: bytes, text: str) -> None:
        sent = self.discord.add_file(data, "image/png")
        said = self.discord.dm(ERIN_ON_DISCORD, text, files=[sent])
        await self.channel.dispatch("MESSAGE_CREATE", said)

    async def tap(self, label: str) -> None:
        message, value = self.discord.button(ERIN_ON_DISCORD, label)
        await self.channel.dispatch(
            "INTERACTION_CREATE", self.discord.tap(ERIN_ON_DISCORD, value, message)
        )

    async def reads(self) -> str:
        edits = [shown(c.body) for c in self.discord.calls("PATCH")]
        return "\n".join(self.discord.texts(ERIN_ON_DISCORD) + edits)


PEOPLE: tuple[type[Person], ...] = (OnTelegram, OnTheWebsite, AtTheWall, OnSlack, OnDiscord)
EVERY = tuple(p.name for p in PEOPLE)


def _cases() -> Iterator[Any]:
    for person in PEOPLE:
        yield pytest.param((person, (person.name,)), id=f"{person.name}-alone")
        yield pytest.param((person, EVERY), id=f"{person.name}-with-the-others")


@pytest.fixture(params=_cases())
async def erin(
    request: pytest.FixtureRequest,
    family: SeededFamily,
    fake_telegram: FakeTelegram,
    fake_slack: FakeSlack,
    fake_discord: FakeDiscord,
    fake_google: FakeGoogle,
    fake_gcal: FakeGcal,
) -> AsyncIterator[Person]:
    kind, surfaces = request.param
    clients = connector_options(google=fake_google, gcal=fake_gcal)
    s = with_surfaces(
        family, fake_telegram, *surfaces, clients=clients, slack=fake_slack, discord=fake_discord
    )
    person = kind(s)
    if isinstance(person, OnSlack):
        person.slack = fake_slack
    if isinstance(person, OnDiscord):
        person.discord = fake_discord
    await s.start()
    async with person.here():
        if len(surfaces) > 1:  # what Themi starts itself goes where she wants it
            family.store.update_settings(family.erin, family.erin.id, first_surface=kind.name)
        yield person
    await s.stop()


async def test_ask_and_follow_up(erin: Person) -> None:
    erin.s.primary.queue_text("Pasta, I think.")
    erin.s.primary.queue_text("With garlic.")
    await erin.say("what's for dinner?")
    assert "Pasta, I think." in await erin.reads()
    await erin.say("how do I make it nicer?")
    assert "With garlic." in await erin.reads()
    said = " ".join(m.text for m in erin.s.primary.requests[-1].messages)
    assert "what's for dinner?" in said and "Pasta, I think." in said
    went = erin.s.app.db.query(
        "SELECT telegram_message_id AS n FROM message_log WHERE direction = 'out'"
    )
    surface_of = erin.s.app.channel.surface_of
    assert {surface_of(erin.s.member("Erin"), r["n"]) for r in went} == {erin.name}


async def test_add_an_event_and_approve_it(
    erin: Person, fake_google: FakeGoogle, fake_gcal: FakeGcal
) -> None:
    async with signed_in(erin.s, "Erin") as (site, csrf):  # her calendar, linked on the website
        away = await site.post("/accounts/link", data={"csrf": csrf})
        back = urlsplit(fake_google.consent(away.headers["location"], ERIN))
        assert (await site.get(f"{back.path}?{back.query}")).status_code in (200, 303)
    event = {"title": "Plumber", "date": "2026-10-22", "start": "09:00", "end": "",
             "location": "", "calendar": "mine"}  # fmt: skip
    erin.s.primary.queue_tool_call("add_calendar_event", event)
    erin.s.primary.queue_text("Done.")
    await erin.say("The plumber's coming Thursday morning")
    assert "Plumber, Thu 22 Oct, 9-10 am, for your calendar" in await erin.reads()
    assert not fake_gcal.events(ERIN, ERIN)
    await erin.tap("Go ahead")
    assert [e["summary"] for e in fake_gcal.events(ERIN, ERIN)] == ["Plumber"]


async def test_answer_a_which_list_card(erin: Person) -> None:
    ask = {"item": "paper towels", "lists": ["Things to Buy", "grocery list"]}
    erin.s.primary.queue_tool_call("ask_which_list", ask)
    await erin.say("paper towels")
    assert "Paper towels: which list?" in await erin.reads()
    await erin.tap("Things to Buy")
    assert on_it(erin.s) == [("paper towels", False)]
    assert "Added paper towels to Things to Buy." in await erin.reads()


@pytest.mark.parametrize(("label", "status"), [("Done", "done"), ("Later", "snoozed")])
async def test_a_nudge_is_ticked_off_or_put_off(erin: Person, label: str, status: str) -> None:
    board = erin.s.app.services.get(keys.taskboard)
    task = await board.create(erin.s.member("Erin"), "Book the dentist", "errand", 1)
    await erin.s.advance(hours=10)
    assert "Book the dentist" in await erin.reads()
    await erin.tap(label)
    assert board.get(task.id).status == status


async def test_say_it_by_voice(erin: Person) -> None:
    erin.s.primary.queue_transcription("what's for dinner?")
    erin.s.primary.queue_text("Pasta.")
    await erin.voice(b"\x1aE\xdf\xa3 fake")
    assert "Pasta." in await erin.reads()
    assert "what's for dinner?" in erin.s.primary.requests[-1].messages[-1].text


async def test_send_a_picture(erin: Person) -> None:
    erin.s.primary.queue_text("A full fridge.")
    await erin.picture(PNG, "what can I make?")
    assert "A full fridge." in await erin.reads()
    asked = erin.s.primary.requests[-1].messages
    assert PNG in [p.data for m in asked for p in m.images]
    assert any("what can I make?" in m.text for m in asked)
