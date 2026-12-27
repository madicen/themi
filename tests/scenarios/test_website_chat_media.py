"""CH5: the website's chat does what Telegram does: pictures and voice notes to Themi, its
pictures and files, a Mini App's page as a link, and the commands under "/"."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from typing import Any

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily
from tests.fixtures.surfaces import on_the_website, signed_in, website, with_website
from tests.scenarios.harness import Scenario
from themi.accounts import Member
from themi.channels.events import MAX_PICTURE_BYTES, Button
from themi.channels.page_chat import NOT_A_PICTURE, TOO_BIG
from themi.core.agent import PICTURE_CAP_TEXT

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40


@pytest.fixture
async def s(family: SeededFamily, fake_telegram: FakeTelegram) -> AsyncIterator[Scenario]:
    scenario = with_website(family, fake_telegram)
    await scenario.start()
    yield scenario
    await scenario.stop()


def erin(s: Scenario) -> Member:
    return website(s).join(s.member("Erin"))


def picture(name: str = "fridge.png", data: bytes = PNG, kind: str = "image/png") -> Any:
    return ("pictures", (name, data, kind))


async def test_a_picture_with_words_reaches_the_agent(s: Scenario) -> None:
    s.primary.queue_text("That's a full fridge.")
    async with signed_in(s, "Erin") as (site, csrf):
        sent = await site.post(
            "/chat", data={"csrf": csrf, "text": "what's in here?"}, files=[picture()]
        )
        assert sent.status_code == 303
        await s.app.outbox.flush()
        page = (await site.get("/chat")).text
    asked = s.primary.requests[-1].messages
    assert any("what's in here?" in m.text for m in asked)
    assert PNG in [p.data for m in asked for p in m.images]
    assert "[a picture] what&#39;s in here?" in page and "That&#39;s a full fridge." in page
    kept = s.app.db.scalar("SELECT COUNT(*) FROM web_chat_files")
    assert kept == 0  # what people send is never kept


async def test_several_are_one_message_and_each_counts(s: Scenario) -> None:
    s.primary.queue_text("Two shelves.")
    async with signed_in(s, "Erin") as (site, csrf):
        await site.post(
            "/chat",
            data={"csrf": csrf, "text": "compare these"},
            files=[picture("a.png"), picture("b.png", PNG + b"b")],
        )
    images = [p.data for m in s.primary.requests[-1].messages for p in m.images]
    assert images == [PNG, PNG + b"b"]
    counted = s.app.db.scalar("SELECT COUNT(*) FROM message_log WHERE kind = 'picture'")
    assert counted == 2


async def test_the_daily_cap_holds_here_too(s: Scenario) -> None:
    s.app.db.execute("UPDATE members SET picture_daily_cap = 0 WHERE id = ?", (erin(s).id,))
    async with signed_in(s, "Erin") as (site, csrf):
        await site.post("/chat", data={"csrf": csrf, "text": "look"}, files=[picture()])
    await s.app.outbox.flush()
    assert on_the_website(s, "Erin") == [PICTURE_CAP_TEXT] and not s.primary.requests


async def test_one_too_big_or_not_a_picture_says_so(s: Scenario) -> None:
    async with signed_in(s, "Erin") as (site, csrf):
        for file, why in (
            (picture(data=b"0" * (MAX_PICTURE_BYTES + 1)), TOO_BIG),
            (picture("notes.txt", b"hello", "text/plain"), NOT_A_PICTURE),
        ):
            answer = await site.post(
                "/chat", data={"csrf": csrf, "text": ""}, files=[file],
                headers={"HX-Request": "true"},
            )  # fmt: skip
            assert why.replace("'", "&#39;") in answer.text
    assert not s.primary.requests


async def test_a_clip_is_transcribed_and_shown_as_heard(s: Scenario) -> None:
    s.primary.queue_transcription("what's for dinner?")
    s.primary.queue_text("Pasta.")
    async with signed_in(s, "Erin") as (site, csrf):
        assert "data-chat-mic" in (await site.get("/chat")).text
        await site.post(
            "/chat/say", data={"csrf": csrf},
            files={"audio": ("clip.webm", b"\x1aE\xdf\xa3 fake", "audio/webm;codecs=opus")},
        )  # fmt: skip
        await website(s).settle()
        await s.app.outbox.flush()
        page = (await site.get("/chat")).text
        assert "what&#39;s for dinner?" in page and "<p>Pasta.</p>" in page
        empty = await site.post("/chat/say", data={"csrf": csrf})
        assert "No sound came through." in empty.text


async def test_themis_pictures_and_files_are_for_their_owner_only(s: Scenario) -> None:
    await website(s).send_photo(erin(s), PNG, "Your day")
    await website(s).send_document(erin(s), b"a,b", "June sheet.csv")
    async with signed_in(s, "Erin") as (site, _):
        page = (await site.get("/chat")).text
        shown, sheet = re.findall(r'href="(/chat/file/\d+)"', page)
        assert f'<img src="{shown}" alt="Your day"' in page and "June sheet.csv" in page
        assert (await site.get(shown)).content == PNG
        file = await site.get(sheet)
        assert file.content == b"a,b"
        assert file.headers["content-disposition"].startswith("attachment")
    async with signed_in(s, "Husband") as (site, _):
        assert (await site.get(shown)).status_code == 404


async def test_a_mini_apps_button_is_a_link_to_the_page_here(s: Scenario) -> None:
    kitchen = Button("Open in kitchen view", "web_app", web_app="https://themi.test/session")
    await website(s).send_text(erin(s), "Cooking.", [kitchen])
    async with signed_in(s, "Erin") as (site, _):
        assert re.search(r'href="/session"[^>]*>Open in kitchen view</a>',
                         (await site.get("/chat")).text)  # fmt: skip


async def test_the_commands_are_listed(s: Scenario) -> None:
    async with signed_in(s, "Erin") as (site, _):
        page = (await site.get("/chat")).text
    assert '<li data-command="/pending">' in page and "See what&#39;s waiting on you" in page


async def test_the_page_works_without_javascript(s: Scenario) -> None:
    async with signed_in(s, "Erin") as (site, _):
        page = (await site.get("/chat")).text
    form = page[page.index('id="say"') - 200 : page.index("</form>", page.index('id="say"'))]
    assert 'enctype="multipart/form-data"' in form and 'type="file" name="pictures"' in form
    assert " required" not in form  # a picture alone can go
