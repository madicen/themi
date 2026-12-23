"""WS6: the Chat page: days marked, Themi's buttons inside its message, Reply and its cancel,
a search of the chat, and suggestions that fill the box without sending."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import httpx

from tests.fakes.wiring import family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import web_client
from tests.scenarios.harness import ModelBank
from tests.scenarios.test_web_chat import signed_in
from themi import clock
from themi.app import App, build_app
from themi.channels.events import Button
from themi.localtime import to_utc_iso
from themi.standard.web_chat import WebChatChannel, WebChatModule, day_marks


def chat_app(family: SeededFamily) -> App:
    modules = [m for m in family_modules() if m.name != "telegram"] + [WebChatModule()]
    return build_app(family.db, family.store.cipher, None, provider_factory=ModelBank(),
                     modules=modules)  # fmt: skip


@asynccontextmanager
async def chat_site(family: SeededFamily) -> AsyncIterator[tuple[App, httpx.AsyncClient, str]]:
    app = chat_app(family)
    async with web_client(SimpleNamespace(app=app)) as site:  # type: ignore[arg-type]
        csrf = await signed_in(site, app, family.erin)
        yield app, site, csrf


async def test_themis_buttons_are_inside_its_message_and_still_act(family: SeededFamily) -> None:
    async with chat_site(family) as (app, site, csrf):
        taps: list[Any] = []

        async def on_tap(event: Any) -> None:
            taps.append(event.button.label)

        app.services.button_handlers["ws6"] = on_tap
        chat = app.services.get(WebChatChannel)
        erin = chat.join(family.erin)
        sent = await app.channel.send_text(erin, "Pick one", [Button("Yes", "ws6", {})])
        page = (await site.get("/chat")).text
        bubble = page[page.index(f'id="m{sent}"') :]
        bubble = bubble[: bubble.index('<div class="chat-actions">')]
        assert '<div class="chat-bubble">' in bubble and f'action="/chat/{sent}/0"' in bubble
        await site.post(f"/chat/{sent}/0", data={"csrf": csrf})
    assert taps == ["Yes"]


async def test_reply_and_dont_reply(family: SeededFamily) -> None:
    async with chat_site(family) as (app, site, _):
        chat = app.services.get(WebChatChannel)
        erin = chat.join(family.erin)
        sent = await app.channel.send_text(erin, "Shall I move the dentist to Friday?")
        page = (await site.get("/chat")).text
        assert f'href="/chat?reply={sent}#say" data-reply="{sent}"' in page
        assert '<div class="chat-replying" hidden>' in page
        replying = (await site.get(f"/chat?reply={sent}")).text
        assert '<div class="chat-replying">' in replying
        assert (
            "Shall I move the dentist to Friday?"
            in replying.split('class="chat-replying-quote">')[1]
        )
        assert f'name="reply_to" value="{sent}"' in replying
        assert (
            '<a class="chat-replying-cancel" href="/chat">Don&#39;t reply</a>'
            in replying.replace("Don't", "Don&#39;t")
        )


async def test_searching_the_chat(family: SeededFamily) -> None:
    async with chat_site(family) as (app, site, _):
        chat = app.services.get(WebChatChannel)
        erin = chat.join(family.erin)
        await app.channel.send_text(erin, "The dentist is on Friday at 10.")
        await app.channel.send_text(erin, "Groceries are in.")
        await app.channel.send_text(erin, "100% sure")
        page = (await site.get("/chat", params={"q": "dentist"})).text
        found = page[page.index('class="chat-found"') : page.index('id="chat-log"')]
        assert "The dentist is on Friday at 10." in found and "Groceries" not in found
        assert '<span class="count">1</span>' in found and "Themi:" in found
        none = (await site.get("/chat", params={"q": "zebra"})).text
        assert "Nothing in the chat says that." in none
        assert (
            "Groceries"
            not in (await site.get("/chat", params={"q": "%"})).text.split('id="chat-log"')[0]
        )  # a % is a %, not "anything"
        assert 'class="chat-found"' not in (await site.get("/chat")).text


async def test_suggestions_fill_the_box_and_dont_send(family: SeededFamily) -> None:
    async with chat_site(family) as (app, site, _):
        page = (await site.get("/chat")).text
        suggest = page[page.index('class="chat-suggest"') : page.index('class="chat-replying"')]
        assert 'data-say="What&#39;s on tomorrow?"' in suggest
        assert 'href="/chat?say=Add%20to%20groceries%3A%20#say"' in suggest
        assert "<form" not in suggest and "hx-post" not in suggest  # a link, never a send
        filled = (await site.get("/chat?say=Add%20to%20groceries%3A%20")).text
        assert ">Add to groceries: </textarea>" in filled
        assert "Enter sends · Shift and Enter for a new line" in page
        assert app.services.get(WebChatChannel).messages(family.erin) == []


def test_days_are_marked_today_yesterday_and_by_date(family: SeededFamily) -> None:
    from themi.standard.web_chat import ChatMessage

    now = clock.now()

    def at(days: float) -> str:
        return to_utc_iso(now - timedelta(days=days))

    msgs = [ChatMessage(i, "in", "x", (), when) for i, when in
            enumerate([at(3), at(3), at(1), at(0), at(0)], 1)]  # fmt: skip
    marks = day_marks(msgs, family.store, now)
    assert set(marks) == {1, 3, 4}
    assert marks[3] == "Yesterday" and marks[4] == "Today"
    assert marks[1][:3] in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
