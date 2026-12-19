"""F59g (Michael's idea #257): talk to Themi from the wall, typed or said. The frame is
shared, so it asks who's talking first; the line goes in as that person's own message, and
the answer shows in the sheet and in Telegram. The scenario starts Wednesday 21 October 2026,
9 am, Los Angeles."""

from __future__ import annotations

import asyncio
import html
import json
import re
from datetime import timedelta
from typing import Any

from tests.fixtures.web import web_client
from tests.integration.test_wall_list_views import csrf, get, post
from tests.integration.test_wall_screen import frame, wall, words
from tests.scenarios.harness import Scenario
from themi import clock
from themi_home.wall_talk import Answering

__all__ = ["wall"]  # the fixture


async def test_the_sheet_asks_whos_talking_first(wall: Scenario) -> None:
    page = (await get(wall, "/wall")).text
    assert 'hx-get="/wall/talk"' in page and "Talk to Themi" in page
    sheet = words((await get(wall, "/wall/talk")).text)
    assert "Who&#39;s this?" in sheet
    assert "Erin" in sheet and "Husband" in sheet


async def test_a_typed_line_is_their_message_and_the_answer_shows(wall: Scenario) -> None:
    husband = wall.member("Husband")
    wall.primary.queue_text("Oat milk's on the grocery list.")
    sheet = (await post(wall, "/wall/talk", member=str(husband.id),
                        text="add oat milk to groceries")).text  # fmt: skip
    await wall.app.services.get(Answering).settle()  # F80c: answered in the background
    turn = wall.primary.requests[-1].messages[0].text
    assert turn.endswith("Husband says:\nadd oat milk to groceries")  # as their own message
    assert "add oat milk to groceries" in sheet  # what they said, in the sheet
    sent = wall.app.db.query("SELECT text FROM outbox WHERE member_id = ?", (husband.id,))
    assert [r["text"] for r in sent] == ["Oat milk's on the grocery list."]  # to Telegram
    await wall.app.outbox.flush()
    lines = (await get(wall, f"/wall/talk/lines?member={husband.id}")).text
    assert "Oat milk&#39;s on the grocery list." in lines


async def test_who_is_kept_for_five_minutes_on_that_frame(wall: Scenario) -> None:
    husband = wall.member("Husband")
    async with web_client(wall) as client:
        await frame(wall, client)
        headers = {"HX-Request": "true"}
        chosen = (await client.get(f"/wall/talk?member={husband.id}", headers=headers)).text
        assert "Hi, Husband" in chosen
        assert "Hi, Husband" in (await client.get("/wall/talk", headers=headers)).text
        clock.advance(timedelta(minutes=6))
        assert "Who&#39;s this?" in (await client.get("/wall/talk", headers=headers)).text
        await client.get(f"/wall/talk?member={husband.id}", headers=headers)
        again = (await client.get("/wall/talk?member=0", headers=headers)).text
        assert "Who&#39;s this?" in again  # "Not Husband?"


async def test_no_one_chosen_or_a_stranger_is_refused(wall: Scenario) -> None:
    assert (await post(wall, "/wall/talk", text="hello")).status_code == 400
    assert (await post(wall, "/wall/talk", member="999", text="hello")).status_code == 404
    async with web_client(wall) as client:  # no frame: back to pairing
        response = await client.post("/wall/talk", data={"member": "1", "text": "hello"})
        assert response.status_code == 401


async def test_a_said_line_is_transcribed_and_answered(wall: Scenario) -> None:
    husband = wall.member("Husband")
    wall.primary.queue_transcription("what's on the grocery list")
    wall.primary.queue_text("Nothing on it right now.")
    async with web_client(wall) as client:
        await frame(wall, client)
        token = await csrf(client)
        sheet = (
            await client.post(
                "/wall/say",
                data={"member": str(husband.id)},
                files={"audio": ("clip.webm", b"\x1aE\xdf\xa3 fake", "audio/webm;codecs=opus")},
                headers={"X-CSRF-Token": token, "HX-Request": "true"},
            )
        ).text
    assert "what&#39;s on the grocery list" in sheet  # what was heard
    transcribe = wall.primary.requests[0]
    assert transcribe.op == "transcribe" and transcribe.audio.endswith(b" fake")
    sent = wall.app.db.query("SELECT text FROM outbox WHERE member_id = ?", (husband.id,))
    assert "Nothing on it right now." in [r["text"] for r in sent]


async def test_the_mic_is_hidden_until_the_frame_says_it_can_record(wall: Scenario) -> None:
    husband = wall.member("Husband")
    sheet = (await get(wall, f"/wall/talk?member={husband.id}")).text
    assert re.search(r"<button[^>]*data-talk-mic[^>]*hidden>", sheet)
    script = re.search(r'src="([^"]*wall\.js[^"]*)"', (await get(wall, "/wall")).text)
    assert script is not None
    js = (await get(wall, script[1])).text
    assert "getUserMedia" in js and "MediaRecorder" in js


# ----- F60d, idea #264: what the mic is doing ------------------------------------------------


async def test_idea_264_the_sheet_has_a_status_line_and_a_cancel(wall: Scenario) -> None:
    husband = wall.member("Husband")
    sheet = (await get(wall, f"/wall/talk?member={husband.id}")).text
    assert re.search(r'<p class="talk-status"[^>]*data-talk-status[^>]*aria-live="polite"', sheet)
    assert re.search(r"<button[^>]*data-talk-cancel[^>]*hidden>", sheet)
    assert 'aria-pressed="false"' in sheet
    assert "catch that" not in sheet


async def test_idea_264_nothing_heard_says_so_on_the_sheet(wall: Scenario) -> None:
    husband = wall.member("Husband")
    wall.primary.queue_transcription("")
    async with web_client(wall) as client:
        await frame(wall, client)
        token = await csrf(client)
        sheet = (
            await client.post(
                "/wall/say",
                data={"member": str(husband.id)},
                files={"audio": ("clip.webm", b"\x1aE\xdf\xa3 quiet", "audio/webm")},
                headers={"X-CSRF-Token": token, "HX-Request": "true"},
            )
        ).text
    assert "I didn't catch that. Try again, or type it." in sheet
    assert re.search(r'class="talk-status missed"', sheet)


# ----- F80c (bugs #326, #327): Send comes back at once; the answer comes through the poll ---


def held(s: Scenario) -> tuple[asyncio.Event, list[str]]:
    """The agent's handler, made to wait until the event is set; what it was given, in order."""
    handler = s.app.channel.handler
    assert handler is not None
    real = handler.handle
    go, seen = asyncio.Event(), []

    async def handle(event: Any, channel: Any) -> None:
        seen.append(event.text)
        await go.wait()
        await real(event, channel)

    handler.handle = handle  # type: ignore[method-assign]
    return go, seen


async def test_bug_327_send_comes_back_before_the_answer(wall: Scenario) -> None:
    husband = wall.member("Husband")
    go, seen = held(wall)
    wall.primary.queue_text("Oat milk's on the grocery list.")
    sheet = (await post(wall, "/wall/talk", member=str(husband.id),
                        text="add oat milk to groceries")).text  # fmt: skip
    assert "add oat milk to groceries" in sheet  # their line, at once
    assert 'id="wall-talk"' in sheet and 'value="add oat milk' not in sheet  # an empty box
    assert "Working it out…" in sheet
    logged = wall.app.db.query(
        "SELECT text FROM message_log WHERE member_id = ? AND direction = 'in'", (husband.id,)
    )
    assert [r["text"] for r in logged][-1] == "add oat milk to groceries"
    await asyncio.sleep(0)
    assert seen == ["add oat milk to groceries"] and not wall.primary.requests
    go.set()
    await wall.app.services.get(Answering).settle()
    await wall.app.outbox.flush()
    lines = (await get(wall, f"/wall/talk/lines?member={husband.id}")).text
    assert "Oat milk&#39;s on the grocery list." in lines and "Working it out" not in lines


async def test_bug_327_a_second_line_waits_its_turn(wall: Scenario) -> None:
    husband = wall.member("Husband")
    go, seen = held(wall)
    wall.primary.queue_text("Added oat milk.").queue_text("Added eggs.")
    for text in ("add oat milk to groceries", "and eggs"):
        await post(wall, "/wall/talk", member=str(husband.id), text=text)
    await asyncio.sleep(0)
    assert seen == ["add oat milk to groceries"]  # the second waits for the first
    go.set()
    await wall.app.services.get(Answering).settle()
    assert seen == ["add oat milk to groceries", "and eggs"]
    turns = [r.messages[0].text for r in wall.primary.requests if r.messages]
    assert any(t.endswith("and eggs") for t in turns)


async def test_a_which_list_card_is_answered_on_the_sheet(wall: Scenario) -> None:
    """F103g (Erin's bug #356): asked on the wall, the buttons were only in Telegram."""
    erin = wall.member("Erin")
    wall.primary.queue_tool_call(
        "ask_which_list", {"item": "laundry soap", "lists": ["Things to Buy", "grocery list"]}
    )
    await post(wall, "/wall/talk", member=str(erin.id), text="laundry soap")
    await wall.app.services.get(Answering).settle()
    await wall.app.outbox.flush()
    lines = (await get(wall, f"/wall/talk/lines?member={erin.id}")).text
    assert "Laundry soap: which list?" in lines and "Done." not in lines
    token = next(
        html.unescape(v)
        for v, name in re.findall(r"hx-vals='([^']*)'[^>]*>([^<]*)</button>", lines)
        if name == "Things to Buy"
    )
    other = wall.member("Husband")  # someone else's sheet can't answer it
    assert "which list?" not in (await get(wall, f"/wall/talk/lines?member={other.id}")).text
    tap = json.loads(token)["tap"]
    await post(wall, "/wall/talk", member=str(other.id), tap=tap)
    assert wall.app.db.query("SELECT 1 FROM list_items WHERE name = 'laundry soap'") == []
    sheet = (await post(wall, "/wall/talk", member=str(erin.id), tap=tap)).text
    assert len(wall.app.db.query("SELECT 1 FROM list_items WHERE name = 'laundry soap'")) == 1
    assert "Added laundry soap to Things to Buy." in sheet
    assert "talk-choices" not in sheet  # answered: no buttons left
