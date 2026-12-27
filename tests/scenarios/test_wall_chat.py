"""CH3, CH4: the wall is a chat of its own, and a card can be answered on any surface. Starts
Wednesday 21 October 2026, 9 am, Los Angeles."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily
from tests.fixtures.surfaces import (
    at_the_wall,
    on_the_website,
    signed_in,
    the_wall,
    website,
    with_wall,
)
from tests.scenarios.harness import Scenario
from themi.autonomy import Decision, ExecutionContext
from themi.channels.events import Button
from themi.channels.outbox import Priority
from themi.channels.surfaces import WALL_FIRST, answers_on

Made = Callable[..., Any]


@pytest.fixture
def made(family: SeededFamily, fake_telegram: FakeTelegram) -> Made:
    @asynccontextmanager
    async def make(*surfaces: str) -> AsyncIterator[Scenario]:
        s = with_wall(family, fake_telegram, *surfaces)
        await s.start()
        try:
            yield s
        finally:
            await s.stop()

    return make


async def card(
    s: Scenario, name: str, summary: str, *, category: str = "grocery_list_add", now: bool = True
) -> tuple[int, list[Any]]:
    """An action of theirs waiting for a yes, and what running it did."""
    ran: list[Any] = []

    async def run(payload: dict[str, Any], ctx: ExecutionContext) -> str:
        ran.append(payload)
        return "It's on the calendar."

    s.app.services.autonomy.executors.register(f"test.{summary}")(run)
    outcome = await s.app.services.autonomy.stage(
        category, s.member(name), summary, {"what": summary}, f"test.{summary}", interactive=now
    )
    await s.app.outbox.flush()
    return outcome.action.id, ran


async def nudge(s: Scenario, name: str, text: str, kind: str = "chat") -> None:
    await s.app.outbox.send(s.member(name), text, priority=Priority.URGENT, kind=kind)
    await s.app.outbox.flush()


def phone(s: Scenario, name: str) -> list[str]:
    chat = s.member(name).telegram_user_id
    assert chat is not None
    return s.telegram.sent_texts(chat)


# ----- CH3: a chat of its own ------------------------------------------------------------------


async def test_the_wall_alone_answers(made: Made) -> None:
    """Telegram off and /chat never opened: the answer had nowhere to go."""
    async with made() as s, at_the_wall(s) as wall:
        s.primary.queue_text("Hello! Pasta tonight.").queue_text("With garlic.")
        assert "Themi answers here." in await wall.talk("Erin")
        assert "wall" in s.app.store.get_member(s.member("Erin").id).channels
        assert "Hello! Pasta tonight." in await wall.say("Erin", "hello")
        assert "With garlic." in await wall.say("Erin", "how?")
        asked = " ".join(m.text for m in s.primary.requests[-1].messages)
        assert "Hello! Pasta tonight." in asked  # it remembers


async def test_asked_at_the_wall_nothing_goes_to_telegram(made: Made) -> None:
    async with made("telegram") as s, at_the_wall(s) as wall:
        s.primary.queue_text("Pasta tonight.")
        assert "Pasta tonight." in await wall.say("Erin", "what's for dinner?")
        assert phone(s, "Erin") == []
        s.primary.queue_text("With garlic.")
        await s.say("Erin", "how?")
        assert phone(s, "Erin") == ["With garlic."]
        assert "Pasta tonight." in " ".join(m.text for m in s.primary.requests[-1].messages)
        assert "With garlic." not in await wall.talk("Erin")  # the wall's own thread


async def test_what_themi_starts_is_a_count_until_they_open_talk(made: Made) -> None:
    async with made() as s, at_the_wall(s) as wall:
        await wall.talk("Erin")  # on it now
        await wall.client.get("/wall/talk?member=0")
        await nudge(s, "Erin", "The bins go out tonight.", "task")
        home = (await wall.client.get("/wall")).text
        assert 'aria-label="1 new"' in home and "The bins go out" not in home
        who = (await wall.client.get("/wall/talk")).text
        assert who.count('aria-label="1 new"') == 1 and "The bins go out" not in who
        assert "The bins go out tonight." in await wall.talk("Erin")
        assert 'aria-label="1 new"' not in (await wall.client.get("/wall")).text


async def test_a_private_nudge_isnt_said_on_the_wall(made: Made) -> None:
    async with made("web_chat") as s, at_the_wall(s) as wall:
        await wall.talk("Erin")
        await nudge(s, "Erin", "An email from the clinic came.", "email")
        sheet = await wall.talk("Erin")
        assert "clinic" not in sheet
        assert "Something's waiting for you on the website." in sheet
        assert on_the_website(s, "Erin") == ["An email from the clinic came."]
        row = s.app.db.one("SELECT surface FROM outbox WHERE kind = 'email'")
        assert row is not None and row["surface"] == "web_chat"  # so its edits go there


async def test_a_private_nudge_for_the_wall_goes_to_their_phone(made: Made) -> None:
    async with made("telegram") as s, at_the_wall(s) as wall:
        await wall.talk("Erin")
        erin = s.app.store.get_member(s.member("Erin").id)
        s.app.store.update_settings(erin, erin.id, first_surface="wall")
        await nudge(s, "Erin", "An email from the clinic came.", "email")
        sheet = await wall.talk("Erin")
        assert "Something's waiting for you on your phone." in sheet and "clinic" not in sheet
        assert phone(s, "Erin") == ["An email from the clinic came."]


async def test_a_message_that_cant_be_answered_says_so(
    made: Made, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with made() as s, at_the_wall(s) as wall:

        async def broken(*_: Any) -> None:
            raise RuntimeError("no")

        monkeypatch.setattr(s.app.channel.handler, "handle", broken)
        assert "That didn't go through. Try it again in a moment." in await wall.say("Erin", "hi")
        monkeypatch.undo()
        s.primary.queue_text("Hello.")
        assert "didn't go through" not in await wall.say("Erin", "hi")


async def test_the_walls_numbers_are_its_own(made: Made) -> None:
    async with made("telegram", "web_chat") as s:
        erin = the_wall(s).join(website(s).join(s.member("Erin")))
        number = await the_wall(s).send_text(erin, "One", [Button("Go", "task", {})])
        assert number > WALL_FIRST
        await s.app.channel.edit_text(erin, number, "Two")
        assert [m.text for m in the_wall(s).messages(erin)] == ["Two"]


# ----- CH4: a card answered on any surface -------------------------------------------------


async def test_an_event_asked_for_at_the_wall_is_approved_there(made: Made) -> None:
    async with made("telegram") as s, at_the_wall(s) as wall:
        await wall.talk("Erin")
        with answers_on(s.member("Erin").id, "wall"):
            action, ran = await card(s, "Erin", "The plumber, Thursday morning")
        assert "The plumber, Thursday morning Go ahead, or not now?" in await wall.talk("Erin")
        sheet = await wall.tap("Erin", "Go ahead")
        assert len(ran) == 1 and "Done. It's on the calendar." in sheet
        assert "Go ahead" not in sheet.replace("Go ahead, or", "")
        assert phone(s, "Erin") == []
        said = s.app.db.one(
            "SELECT detail FROM action_audit WHERE action_id = ? AND event = 'approved'", (action,)
        )
        assert said is not None and said["detail"] == "from the wall"


async def test_a_card_on_telegram_is_answered_at_the_wall(made: Made) -> None:
    async with made("telegram") as s, at_the_wall(s) as wall:
        action, ran = await card(s, "Erin", "The plumber, Thursday")
        assert any("The plumber" in t for t in phone(s, "Erin"))
        assert "1 waiting on you" in await wall.talk("Erin")
        assert "waiting on you" not in await wall.talk("Husband")
        sheet = await wall.tap("Erin", "Go ahead")
        assert len(ran) == 1 and "It's on the calendar." in sheet
        assert "waiting on you" not in sheet
        edits = s.telegram.calls("editMessageText")
        assert "Done. It's on the calendar." in str(edits[-1])
        # a second tap, from a sheet drawn before
        erin = str(s.member("Erin").id)
        again = await wall.client.post(
            "/wall/talk",
            data={"member": erin, "card": str(action), "answer": "approve"},
            headers=wall.headers,
        )
        assert "already taken care of" in again.text and len(ran) == 1


async def test_someone_elses_name_cant_answer_it(made: Made) -> None:
    async with made("telegram") as s, at_the_wall(s) as wall:
        action, ran = await card(s, "Husband", "The dentist, Friday")
        erin = s.app.store.get_member(s.member("Erin").id)
        guest = next(m for m in s.app.store.list_members() if m.role != "admin")
        for who in {erin.id, guest.id} - {s.member("Husband").id}:
            if s.app.services.autonomy.open_for(s.app.store.get_member(who)):
                continue  # an admin may answer a household one
            await wall.client.post(
                "/wall/talk",
                data={"member": str(who), "card": str(action), "answer": "approve"},
                headers=wall.headers,
            )
        assert ran == []


async def test_an_email_reply_is_never_on_the_wall(made: Made) -> None:
    async with made("telegram") as s, at_the_wall(s) as wall:
        action, ran = await card(s, "Erin", "A reply to the clinic", category="email_reply")
        sheet = await wall.talk("Erin")
        assert "clinic" not in sheet and "waiting on you" not in sheet
        sheet = await wall.say("Erin", "yes")
        assert "That one's for your phone or the website." in sheet
        assert ran == [] and "clinic" not in sheet
        refused = await wall.client.post(
            "/wall/talk",
            data={"member": str(s.member("Erin").id), "card": str(action), "answer": "approve"},
            headers=wall.headers,
        )
        assert ran == [] and refused.status_code == 200


async def test_a_hidden_card_never_makes_yes_ask_which(made: Made) -> None:
    async with made("telegram") as s, at_the_wall(s) as wall:
        _, private = await card(s, "Erin", "A reply to the clinic", category="email_reply")
        _, shown = await card(s, "Erin", "The plumber, Thursday")
        sheet = await wall.say("Erin", "yes")
        assert len(shown) == 1 and private == []
        assert "clinic" not in sheet


async def test_a_private_card_asked_for_at_the_wall_goes_to_their_phone(made: Made) -> None:
    async with made("telegram") as s, at_the_wall(s) as wall:
        await wall.talk("Erin")
        with answers_on(s.member("Erin").id, "wall"):
            await card(s, "Erin", "A reply to the clinic", category="email_reply")
        assert any("A reply to the clinic" in t for t in phone(s, "Erin"))
        sheet = await wall.talk("Erin")
        assert "That one's for your phone or the website." in sheet and "clinic" not in sheet


async def test_a_card_on_telegram_is_answered_on_the_website(made: Made) -> None:
    async with made("telegram", "web_chat") as s:
        action, ran = await card(s, "Erin", "A reply to the clinic", category="email_reply")
        async with signed_in(s, "Erin") as (site, token):
            page = (await site.get("/chat")).text
            assert "1 waiting on you" in page and "A reply to the clinic" in page
            done = await site.post(
                f"/chat/waiting/{action}", data={"csrf": token, "answer": "approve"}
            )
            assert done.status_code == 303 and len(ran) == 1
            assert "1 waiting on you" not in (await site.get("/chat")).text


async def test_answered_on_telegram_the_walls_card_shows_it(made: Made) -> None:
    async with made("telegram") as s, at_the_wall(s) as wall:
        await wall.talk("Erin")
        with answers_on(s.member("Erin").id, "wall"):
            action, ran = await card(s, "Erin", "The plumber, Thursday")
        await s.app.approvals.resolve(action, Decision.APPROVE, s.member("Erin"))
        assert "Done. It's on the calendar." in await wall.talk("Erin")
        assert len(ran) == 1
