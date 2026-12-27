"""CH1, CH2: every message knows its surface, Themi has one memory across them, and an answer
comes back where it was asked. Telegram and the website's chat, both on. Starts Wednesday 21
October 2026, 9 am, Los Angeles."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily
from tests.fixtures.surfaces import on_the_website, signed_in, website, with_website
from tests.scenarios.harness import Scenario
from themi import clock
from themi.autonomy import ExecutionContext
from themi.channels.events import Button
from themi.channels.outbox import NOWHERE_KEPT, Priority
from themi.channels.surfaces import WEB_FIRST


@pytest.fixture
async def both(family: SeededFamily, fake_telegram: FakeTelegram) -> AsyncIterator[Scenario]:
    s = with_website(family, fake_telegram)
    await s.start()
    yield s
    await s.stop()


async def ask_for(s: Scenario, name: str, summary: str, ran: list[Any]) -> int:
    """An action of theirs that waits for a yes."""

    async def run(payload: dict[str, Any], ctx: ExecutionContext) -> str:
        ran.append(payload)
        return "Done that."

    if "test.run" not in s.app.services.autonomy.executors:
        s.app.services.autonomy.executors.register("test.run")(run)
    outcome = await s.app.services.autonomy.stage(
        "calendar_event", s.member(name), summary, {"what": summary}, "test.run", interactive=True
    )
    return outcome.action.id


def texts(s: Scenario, name: str) -> list[str]:
    """Everything sent to their Telegram so far."""
    chat = s.member(name).telegram_user_id
    assert chat is not None
    return s.telegram.sent_texts(chat)


# ----- CH1: one memory, and numbers that say where ------------------------------------------


async def test_the_website_remembers_what_was_just_said(both: Scenario) -> None:
    both.primary.queue_text("Pasta, I think.")
    both.primary.queue_text("With garlic.")
    await website(both).receive(both.member("Erin"), "what's for dinner?")
    await website(both).receive(both.member("Erin"), "how do I make it nicer?")
    said = " ".join(m.text for m in both.primary.requests[-1].messages)
    assert "what's for dinner?" in said and "Pasta, I think." in said


async def test_telegram_knows_what_was_said_on_the_website(both: Scenario) -> None:
    both.primary.queue_text("Pasta, I think.")
    both.primary.queue_text("With garlic.")
    await website(both).receive(both.member("Erin"), "what's for dinner?")
    await both.say("Erin", "how do I make it nicer?")
    assert "Pasta, I think." in " ".join(m.text for m in both.primary.requests[-1].messages)


async def test_numbers_are_never_shared(both: Scenario) -> None:
    erin = website(both).join(both.member("Erin"))
    first = await website(both).send_text(erin, "One")
    assert first > WEB_FIRST
    rows = both.app.db.query("SELECT telegram_message_id AS n FROM message_log WHERE text = 'One'")
    assert [r["n"] for r in rows] == [first]


async def test_an_edit_goes_to_the_surface_the_message_is_on(both: Scenario) -> None:
    ran: list[Any] = []
    action = await ask_for(both, "Erin", "Dentist, Tuesday 3 pm", ran)  # in Telegram, her own
    both.primary.queue_text("Hello.")
    await website(both).receive(both.member("Erin"), "hi")  # she moves to the website
    await both.app.approvals.resolve(action, "approve", both.member("Erin"))  # type: ignore[arg-type]
    assert ran and "Done that." in both.edits("Erin")[-1]["text"]
    assert on_the_website(both, "Erin") == ["Hello."]


async def test_a_reaction_on_one_surface_answers_only_its_own_card(both: Scenario) -> None:
    ran: list[Any] = []
    await ask_for(both, "Erin", "On Telegram", ran)
    chat = website(both)
    erin = chat.join(both.member("Erin"))
    card = await chat.send_text(erin, "Something else entirely")
    await chat.react_as(erin, card, "✅")
    assert ran == []


async def test_a_button_is_answered_once(both: Scenario) -> None:
    taps: list[str] = []

    async def on_tap(event: Any) -> None:
        taps.append(event.surface)

    both.app.services.button_handlers["ch1"] = on_tap
    chat = website(both)
    erin = chat.join(both.member("Erin"))
    card = await chat.send_text(erin, "Pick", [Button("Yes", "ch1"), Button("No", "ch1")])
    assert await chat.press(erin, card, 0)
    assert not await chat.press(erin, card, 1)
    assert taps == ["web_chat"]


# ----- CH2: answered where it was asked --------------------------------------------------------


async def test_an_answer_and_its_card_stay_on_the_website(both: Scenario) -> None:
    ran: list[Any] = []

    async def handle(event: Any) -> None:
        await ask_for(both, "Erin", "Dentist, Tuesday 3 pm", ran)

    both.app.services.add_command("/dentist", lambda m, a: handle(None), "")
    before = texts(both, "Erin")
    await website(both).receive(both.member("Erin"), "/dentist")
    assert "Dentist, Tuesday 3 pm" in on_the_website(both, "Erin")[-1]
    after = texts(both, "Erin")
    assert after == before


async def test_two_surfaces_at_once_each_get_their_own_answer(both: Scenario) -> None:
    go = asyncio.Event()

    async def slow(member: Any, argument: str) -> None:
        await go.wait()
        await both.app.outbox.send(member, f"For {argument}", priority=Priority.REPLY)

    both.app.services.add_command("/slow", slow, "")
    web = asyncio.create_task(website(both).receive(both.member("Erin"), "/slow web"))
    phone = asyncio.create_task(both.say("Erin", "/slow phone"))
    await asyncio.sleep(0.05)
    go.set()
    await web
    assert await phone == ["For phone"]
    assert on_the_website(both, "Erin") == ["For web"]


async def nudge(s: Scenario, text: str) -> None:
    await s.app.outbox.send(s.member("Erin"), text, priority=Priority.NORMAL, kind="task")
    await s.app.outbox.flush()


async def test_a_nudge_still_goes_to_her_phone_after_the_website(both: Scenario) -> None:
    both.primary.queue_text("Hello.")
    await website(both).receive(both.member("Erin"), "hi")
    await nudge(both, "The bins go out tonight.")
    assert "The bins go out tonight." in texts(both, "Erin")
    assert on_the_website(both, "Erin") == ["Hello."]


async def test_the_setting_moves_the_nudges(both: Scenario) -> None:
    async with signed_in(both, "Erin") as (site, _):
        await site.get("/chat")
        assert "Where Themi writes to you first" in (await site.get("/settings")).text
    erin = both.member("Erin")
    both.app.store.update_settings(erin, erin.id, first_surface="web_chat")
    await nudge(both, "The bins go out tonight.")
    assert on_the_website(both, "Erin") == ["The bins go out tonight."]


async def test_telegram_turned_off_sends_what_waits_to_the_website(both: Scenario) -> None:
    website(both).join(both.member("Erin"))
    await both.app.outbox.send(
        both.member("Erin"), "Later on", priority=Priority.NORMAL,
        not_before=clock.now() + timedelta(hours=1),
    )  # fmt: skip
    del both.app.channel.channels["telegram"]
    clock.advance(timedelta(hours=2))
    await both.app.outbox.flush()
    assert on_the_website(both, "Erin") == ["Later on"]


async def test_someone_on_no_surface_waits_and_is_given_up_after_a_day(both: Scenario) -> None:
    del both.app.channel.channels["telegram"]
    erin = both.member("Erin")
    await both.app.outbox.send(erin, "Anyone there?", priority=Priority.REPLY)
    assert both.app.outbox.waiting_for_a_surface() == 1
    for _ in range(20):  # it isn't using up its tries
        clock.advance(timedelta(minutes=6))
        await both.app.outbox.flush()
    assert both.app.outbox.waiting_for_a_surface() == 1
    website(both).join(erin)
    clock.advance(timedelta(minutes=6))
    await both.app.outbox.flush()
    assert on_the_website(both, "Erin") == ["Anyone there?"]
    del both.app.channel.channels["web_chat"]
    await both.app.outbox.send(erin, "And now?", priority=Priority.REPLY)
    clock.advance(NOWHERE_KEPT + timedelta(minutes=1))
    await both.app.outbox.flush()
    assert both.app.outbox.waiting_for_a_surface() == 0


async def test_a_nudge_nobody_has_seen_teaches_nothing(both: Scenario) -> None:
    erin = website(both).join(both.member("Erin"))
    both.app.store.update_settings(erin, erin.id, first_surface="web_chat")
    await nudge(both, "The bins go out tonight.")
    outcomes = both.app.services.outcomes
    assert outcomes is not None
    clock.advance(timedelta(days=2))
    assert outcomes.expire() == 0
    async with signed_in(both, "Erin") as (site, _):
        assert 'aria-label="1 new"' in await _bar_with_chat(both, site)
        await site.get("/chat")
        assert 'aria-label="1 new"' not in (await site.get("/")).text
    clock.advance(timedelta(hours=1))
    assert outcomes.expire() == 0  # seen an hour ago: there's still time
    clock.advance(timedelta(days=1))
    assert outcomes.expire() == 1


async def _bar_with_chat(s: Scenario, site: Any) -> str:
    erin = s.member("Erin")
    s.app.store.set_menu_bar(erin, erin.id, ["/", "/chat"])
    return str((await site.get("/")).text)
