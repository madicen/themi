"""CH6: the wall's Talk does what Telegram does: every button, Themi's pictures, a reply to a
line, 👍 and 👎, a picture from the frame's camera, and an answer sent on to their phone."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from typing import Any

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily
from tests.fixtures.surfaces import Frame, at_the_wall, the_wall, with_wall
from tests.integration.test_wall_screen import task
from tests.scenarios.harness import Scenario
from themi.accounts import Member
from themi.channels.events import Button
from themi.channels.surfaces import answers_on

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40


@pytest.fixture
async def s(family: SeededFamily, fake_telegram: FakeTelegram) -> AsyncIterator[Scenario]:
    scenario = with_wall(family, fake_telegram, "telegram")
    await scenario.start()
    yield scenario
    await scenario.stop()


def erin(s: Scenario) -> Member:
    return the_wall(s).join(s.member("Erin"))


async def page(wall: Frame, name: str = "Erin") -> str:
    return (await wall.client.get(f"/wall/talk?member={wall.s.member(name).id}")).text


async def do(wall: Frame, **data: Any) -> str:
    form = {"member": str(wall.s.member("Erin").id)} | {k: str(v) for k, v in data.items()}
    return (await wall.client.post("/wall/talk", data=form, headers=wall.headers)).text


async def test_a_task_cards_buttons_work_on_the_wall(s: Scenario) -> None:
    async with at_the_wall(s) as wall:
        made = await task(s, "Erin", "Water the plants", due=s.today())
        task_id = getattr(made, "id", made)
        with answers_on(erin(s).id, "wall"):
            await the_wall(s).send_text(
                erin(s), "Water the plants is due.",
                [Button("Done", "task", {"task": task_id, "action": "done"})],
            )  # fmt: skip
        await wall.tap("Erin", "Done")
        row = s.app.db.one("SELECT status FROM tasks WHERE id = ?", (task_id,))
        assert row is not None and row["status"] == "done"


async def test_a_link_isnt_offered_but_the_body_double_opens_here(s: Scenario) -> None:
    async with at_the_wall(s) as wall:
        away = Button("Open", "web_app", web_app="https://themi.test/session")
        await the_wall(s).send_text(erin(s), "Cooking.", [away], kind="cooking")
        assert ">Open<" not in await page(wall)
        await the_wall(s).send_text(erin(s), "Here with you.", [away], kind="body_double")
        assert re.search(r'hx-get="/wall/focus"[^>]*>Open<', await page(wall))


async def test_a_picture_shows_to_whoever_is_talking(s: Scenario) -> None:
    async with at_the_wall(s) as wall:
        with answers_on(erin(s).id, "wall"):
            await s.app.outbox.send_photo(erin(s), PNG, "Your day")
        found = re.search(r'src="(/wall/talk/file/\d+)" alt="Your day"', await page(wall))
        assert found
        shown = await wall.client.get(found[1])
        assert shown.content == PNG and shown.headers["cache-control"] == "no-store"
        await page(wall, "Husband")  # someone else is talking now
        assert (await wall.client.get(found[1])).status_code == 404


async def test_a_reply_says_which_line(s: Scenario) -> None:
    async with at_the_wall(s) as wall:
        first = await the_wall(s).send_text(erin(s), "Pasta or soup?")
        assert f'data-talk-reply="{first}"' in await page(wall)
        s.primary.queue_text("Pasta it is.")
        await do(wall, text="the first", reply_to=first)
        await the_wall(s).settle()
        assert '<span class="talk-quote">Pasta or soup?</span>' in await page(wall)


async def test_a_thumbs_down_marks_the_reply(s: Scenario) -> None:
    async with at_the_wall(s) as wall:
        s.primary.queue_text("It's Monday.")
        await wall.say("Erin", "what day is it?")
        number = the_wall(s).messages(erin(s))[-1].id
        sheet = await do(wall, react=number, emoji="👎")
        assert re.search(r'class="on" aria-pressed="true"\s+aria-label="Wrong answer"', sheet)
        logged = s.app.db.one("SELECT text FROM message_log WHERE kind = 'reaction'")
        assert logged is not None and logged["text"] == "[reacted 👎]"


async def test_a_picture_from_the_camera(s: Scenario) -> None:
    async with at_the_wall(s) as wall:
        sheet = await page(wall)
        assert re.search(r"<label[^>]*data-talk-camera[^>]*hidden>", sheet)  # until there's one
        s.primary.queue_text("A full fridge.")
        await wall.client.post(
            "/wall/show",
            data={"member": str(erin(s).id), "text": "what can I make?"},
            files={"pictures": ("picture.jpg", PNG, "image/jpeg")},
            headers=wall.headers,
        )
        await the_wall(s).settle()
        await s.app.outbox.flush()
        assert PNG in [p.data for m in s.primary.requests[-1].messages for p in m.images]
        assert "A full fridge." in await wall.talk("Erin")


async def test_an_answer_goes_on_to_their_phone(s: Scenario) -> None:
    async with at_the_wall(s) as wall:
        s.primary.queue_text("Two cups of oats, one of milk.")
        await wall.say("Erin", "how much oats?")
        assert "Send to my phone" in await wall.talk("Erin")
        assert "Sent." in await wall.tap("Erin", "Send to my phone")
        await s.app.outbox.flush()
        assert s.inbox("Erin") == ["Two cups of oats, one of milk."]


async def test_an_answer_after_the_sheet_closed_is_a_count(s: Scenario) -> None:
    async with at_the_wall(s) as wall:
        s.primary.queue_text("It takes an hour.")
        await wall.client.post(
            "/wall/talk",
            data={"member": str(erin(s).id), "text": "how long is the drive?"},
            headers=wall.headers,
        )  # the sheet that came back is the last one drawn
        await the_wall(s).settle()
        await s.app.outbox.flush()
        home = (await wall.client.get("/wall")).text
        assert 'aria-label="1 new"' in home and "It takes an hour" not in home
