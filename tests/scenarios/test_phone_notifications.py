"""AP8b: Themi's messages in the website's chat, on someone's own phone."""

from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator, Iterator
from datetime import timedelta

import httpx
import pytest

from tests.fakes.push_server import Browser, FakePush
from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import visiting, web_client
from tests.integration.test_wall_page import paired
from tests.scenarios.harness import Scenario
from themi import clock
from themi.accounts import Member
from themi.channels.outbox import Priority
from themi.standard import web_chat_push
from themi.standard.web_chat import WebChatChannel, WebChatModule
from themi.standard.web_chat_push import WebPush
from themi.web.auth import COOKIE_NAME, WebAuth
from themi_home.wall import WallModule

IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X)"


@pytest.fixture
def apple(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakePush]:
    server = FakePush()
    server.start()
    monkeypatch.setattr(web_chat_push, "known_server", lambda url: url.startswith(server.url))
    yield server
    server.stop()


@pytest.fixture
async def home(family: SeededFamily, fake_telegram: FakeTelegram) -> AsyncIterator[Scenario]:
    modules = [*family_modules(), WebChatModule(), WallModule()]
    scenario = Scenario(family, fake_telegram, modules=modules)
    await scenario.start()
    try:
        yield scenario
    finally:
        await scenario.stop()


def push_of(s: Scenario) -> WebPush:
    return s.app.services.get(WebPush)


def only_the_website(s: Scenario, name: str) -> Member:
    """Someone with no Telegram, as with Private on."""
    member = s.member(name)
    s.app.db.execute(
        "DELETE FROM member_identities WHERE member_id = ? AND channel = 'telegram'", (member.id,)
    )
    s.app.services.get(WebChatChannel).join(s.app.store.get_member(member.id))
    return s.app.store.get_member(member.id)


async def signed_in(s: Scenario, client: httpx.AsyncClient, name: str) -> str:
    """By the site's own cookie: a sign-in link would come on Telegram."""
    auth = WebAuth(s.app.store)
    member = s.app.store.member_by_name(name)
    assert member is not None
    token = auth.start_session(member)
    client.cookies.set(COOKIE_NAME, token, domain="themi.test")
    session = auth.session(token)
    assert session is not None
    return session.csrf_token


async def turned_on(
    s: Scenario, site: httpx.AsyncClient, csrf: str, apple: FakePush
) -> tuple[Browser, int]:
    phone = apple.browser()
    answer = await site.post(
        "/chat/notifications/on", data={"csrf": csrf, **phone.form()},
        headers={"User-Agent": IPHONE},
    )  # fmt: skip
    assert answer.status_code == 200, answer.text
    await push_of(s).settle()
    return phone, answer.json()["phone"]


async def tell(
    s: Scenario, member: Member, text: str, priority: Priority = Priority.URGENT
) -> None:
    await s.app.services.outbox.send(member, text, priority=priority, kind="chat")
    await push_of(s).settle()


async def test_a_reminder_reaches_her_phone_with_the_page_closed(
    home: Scenario, apple: FakePush
) -> None:
    erin = only_the_website(home, "Erin")
    async with web_client(home) as site:
        csrf = await signed_in(home, site, "Erin")
        page = (await site.get("/chat/notifications")).text
        assert push_of(home).public_key() in page and "It can't read them" in page
        phone, _ = await turned_on(home, site, csrf, apple)
        assert phone.shown()[0]["body"] == "Notifications are on for this iPhone."
        assert "iPhone" in (await site.get("/chat/notifications")).text

    await tell(home, erin, "Time for your evening pill.")
    said = phone.shown()[-1]
    assert said["body"] == "Time for your evening pill."
    async with web_client(home) as site:
        await signed_in(home, site, "Erin")
        chat = (await site.get("/chat")).text
        assert f'id="{said["url"].partition("#")[2]}"' in chat  # what pressing it opens

    headers, body = phone.posted[-1]
    assert b"pill" not in body  # the server between can't read it
    assert headers["content-encoding"] == "aes128gcm" and headers["ttl"] == "86400"
    token = headers["authorization"].removeprefix("vapid t=").partition(",")[0]
    claims = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))
    assert claims["aud"] == apple.url
    assert 0 < claims["exp"] - clock.now().timestamp() <= 86400
    assert "@" not in claims["sub"]  # nobody's own address


async def test_on_telegram_nobody_is_told_twice(home: Scenario, apple: FakePush) -> None:
    async with web_client(home) as site:
        csrf = await signed_in(home, site, "Erin")
        phone, _ = await turned_on(home, site, csrf, apple)
        assert "Telegram" in (await site.get("/chat/notifications")).text
    before = len(phone.posted)
    await tell(home, home.member("Erin"), "Time for your evening pill.")
    assert "Time for your evening pill." in home.inbox("Erin")
    assert len(phone.posted) == before


async def test_quiet_hours_hold_it(home: Scenario, apple: FakePush) -> None:
    erin = only_the_website(home, "Erin")
    async with web_client(home) as site:
        phone, _ = await turned_on(home, site, await signed_in(home, site, "Erin"), apple)
    before = len(phone.posted)
    clock.advance(timedelta(hours=17))  # 2 am
    await tell(home, erin, "The library books are due.", Priority.NORMAL)
    assert len(phone.posted) == before


async def test_nothing_while_shes_writing_in_the_chat(home: Scenario, apple: FakePush) -> None:
    erin = only_the_website(home, "Erin")
    async with web_client(home) as site:
        csrf = await signed_in(home, site, "Erin")
        phone, _ = await turned_on(home, site, csrf, apple)
        before = len(phone.posted)
        home.primary.queue_text("Hello!")
        await site.post("/chat", data={"csrf": csrf, "text": "hi"})
        await push_of(home).settle()
        assert len(phone.posted) == before
        clock.advance(timedelta(minutes=2))
        await tell(home, erin, "The oven is still on.")
        assert len(phone.posted) == before + 1


async def test_a_phone_the_server_says_is_gone_is_forgotten(
    home: Scenario, apple: FakePush
) -> None:
    erin = only_the_website(home, "Erin")
    async with web_client(home) as site:
        await turned_on(home, site, await signed_in(home, site, "Erin"), apple)
    apple.status = 410
    await tell(home, erin, "One")
    assert push_of(home).phones(erin.id) == []


async def test_a_server_thats_down_is_tried_again_until_its_seen(
    home: Scenario, apple: FakePush
) -> None:
    erin = only_the_website(home, "Erin")
    async with web_client(home) as site:
        csrf = await signed_in(home, site, "Erin")
        phone, _ = await turned_on(home, site, csrf, apple)
        await site.get("/chat")
        sent = len(phone.posted)
        chat, push = home.app.services.get(WebChatChannel), push_of(home)
        apple.status = 503
        await tell(home, erin, "One")  # the message itself is in the chat all the same
        assert chat.unseen(erin.id) == 1 and len(phone.posted) == sent
        apple.status = 201
        assert await push.try_again(chat.unseen_text) == 1
        assert phone.shown()[-1]["body"] == "One"
        assert await push.try_again(chat.unseen_text) == 0  # once

        apple.status = 503
        await tell(home, erin, "Two")
        await site.get("/chat")  # she's seen it: no more tries
        assert await push.try_again(chat.unseen_text) == 0
        await tell(home, erin, "Three")
        clock.advance(timedelta(hours=1))
        assert await push.try_again(chat.unseen_text) == 0
        assert home.app.db.scalar("SELECT COUNT(*) FROM web_push_waiting") == 0


async def test_signing_out_or_turning_off_stops_it(home: Scenario, apple: FakePush) -> None:
    erin = only_the_website(home, "Erin")
    push = push_of(home)
    async with web_client(home) as site, web_client(home) as other:
        csrf = await signed_in(home, site, "Erin")
        _, first = await turned_on(home, site, csrf, apple)
        other_csrf = await signed_in(home, other, "Erin")
        await turned_on(home, other, other_csrf, apple)
        assert len(push.phones(erin.id)) == 2
        await site.post(f"/chat/notifications/{first}/off", data={"csrf": csrf})
        assert len(push.phones(erin.id)) == 1
        await other.post("/logout", data={"csrf": other_csrf})
        assert push.phones(erin.id) == []


async def test_the_page_opened_later_keeps_it_going_for_its_own_person(
    home: Scenario, apple: FakePush
) -> None:
    erin, husband = home.member("Erin"), home.member("Husband")
    push = push_of(home)
    async with web_client(home) as site:
        csrf = await signed_in(home, site, "Erin")
        _, number = await turned_on(home, site, csrf, apple)
        moved = apple.browser()  # the browser's address changed
        form = {"csrf": csrf, "phone": str(number), **moved.form()}
        assert (await site.post("/chat/notifications/on", data=form)).json() == {"phone": number}
        assert [p.id for p in push.phones(erin.id)] == [number]
        # someone else signs in on that phone: Erin's messages stop there, and his don't start
        csrf = await signed_in(home, site, "Husband")
        form["csrf"] = csrf
        assert (await site.post("/chat/notifications/on", data=form)).json() == {"phone": None}
        assert push.phones(erin.id) == [] and push.phones(husband.id) == []


async def test_never_on_a_frame_or_in_a_visit(home: Scenario, apple: FakePush) -> None:
    async with web_client(home) as frame:
        await paired(home, frame)
        csrf = await signed_in(home, frame, "Erin")  # signed in for real, on the frame's browser
        page = (await frame.get("/chat/notifications")).text
        assert "This screen is for everyone here" in page and "Turn on" not in page
        form = {"csrf": csrf, **apple.browser().form()}
        assert (await frame.post("/chat/notifications/on", data=form)).status_code == 403
    async with web_client(home) as frame:
        form["csrf"] = await visiting(home, frame, "Erin")
        assert (await frame.get("/chat/notifications")).status_code == 403
        assert (await frame.post("/chat/notifications/on", data=form)).status_code == 403
        assert "push.js" not in (await frame.get("/chat")).text
    assert push_of(home).phones(home.member("Erin").id) == []


async def test_what_is_kept_is_encrypted(home: Scenario, apple: FakePush) -> None:
    async with web_client(home) as site:
        phone, _ = await turned_on(home, site, await signed_in(home, site, "Erin"), apple)
    kept = home.app.db.query("SELECT * FROM web_push_phones") + home.app.db.query(
        "SELECT * FROM web_push_key"
    )
    said = repr([dict(row) for row in kept])
    assert phone.url not in said and phone.form()["auth"] not in said and "PRIVATE KEY" not in said


async def test_an_address_of_somebodys_choosing_is_refused(home: Scenario) -> None:
    async with web_client(home) as client:
        csrf = await signed_in(home, client, "Erin")
        form = {"csrf": csrf, **Browser("https://192.168.1.1/admin").form()}
        assert (await client.post("/chat/notifications/on", data=form)).status_code == 400
