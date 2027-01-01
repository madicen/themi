"""NY4: the grown-ups' side of New Year's Eve, in their own chats and never on the wall: when the
children's ball drops, holding it, and sending it down."""

from __future__ import annotations

import html
import logging
from collections.abc import AsyncIterator
from datetime import timedelta

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily, adults
from tests.fixtures.new_year import chosen, eve, go, new_year, page, with_new_year
from tests.fixtures.web import web_client
from tests.integration.test_wall_screen import frame
from tests.scenarios.harness import Scenario
from tests.scenarios.test_new_year_wall import LAYER, VIEW, ball, banner, born
from themi import clock
from themi.core.tools import ToolContext, ToolFailed
from themi_home import wall_talk
from themi_home.new_year import NewYear, when_ball_drops
from themi_home.new_year_side import ball_drop
from themi_home.new_year_wall import NewYearWall
from themi_home.off_the_wall import IN_CHAT

ASKED = "One minute to go. The ball's waiting at the top until one of you sends it."
TOLD = "Ten minutes to June's ball drop. If you need longer, I can hold it."


@pytest.fixture
async def s(family: SeededFamily, fake_telegram: FakeTelegram) -> AsyncIterator[Scenario]:
    async with with_new_year(family, fake_telegram, wait_for_word=True) as scenario:
        born(scenario, "June")
        go(eve(17))
        yield scenario


async def tell(s: Scenario, name: str, text: str, action: str, **more: object) -> str:
    s.primary.queue_tool_call("ball_drop", {"action": action, **more})
    [said] = await s.say(name, text)  # one model call: the words are Themi's own
    return said


async def refused(s: Scenario, text: str, action: str, **more: object) -> str:
    s.primary.queue_tool_call("ball_drop", {"action": action, **more})
    s.primary.queue_text("Sorry!")
    return " ".join(await s.say("Erin", text))


async def to(s: Scenario, *when: int) -> None:
    go(eve(*when))
    await s.run_periodic("new_year.word")


async def phase(s: Scenario) -> str:
    return str((ball(await page(s, LAYER)) or {}).get("phase", ""))


async def test_the_evening_from_start_to_finish(s: Scenario) -> None:
    said = await tell(s, "Erin", "Can the ball drop at 7:00 for June tonight?", "set", at="19:00")
    assert said == (
        "Yes. June's ball drops on the wall at 7 pm. That's midnight in Rio de Janeiro. "
        "The wall's clock hides from 6 pm."
    )
    await to(s, 18, 49, 30)
    assert TOLD not in s.inbox("Erin")
    await to(s, 18, 50)
    await to(s, 18, 50, 30)
    for name in ("Erin", "Husband"):
        assert s.inbox(name).count(TOLD) == 1
        assert s.last_buttons(name) == ["Hold 10 min", "Leave it"]
    assert await s.tap("Husband", "Hold 10 min") == [
        "Held. It drops at 7:10 pm now, and the wall says it's our own midnight."
    ]
    [edit] = s.edits("Erin")[-1:]
    assert edit["text"] == "Husband held it. It drops at 7:10 pm now."
    assert "Hold 10 min" not in str(edit.get("reply_markup"))
    assert "Our own midnight In 19 min" in banner(await page(s))

    await to(s, 19, 8, 50)
    assert await phase(s) == "before"
    await to(s, 19, 9)
    await to(s, 19, 9, 30)
    for name in ("Erin", "Husband"):
        assert s.inbox(name).count(ASKED) == 1
        assert s.last_buttons(name) == ["Send it down", "Hold 10 min"]
    waiting = ball(await page(s, LAYER))
    assert waiting is not None and (waiting["phase"], waiting["left"]) == ("waiting", 60000)
    assert banner(await page(s)).endswith("Nearly time")
    await to(s, 19, 12)
    assert await phase(s) == "waiting"  # for as long as it takes
    assert await s.tap("Erin", "Send it down") == ["Down it comes. It lands at 7:13 pm."]
    assert s.edits("Husband")[-1]["text"] == "Erin sent it down."
    falling = ball(await page(s, LAYER))
    assert falling is not None and (falling["phase"], falling["left"]) == ("falling", 60000)
    await to(s, 19, 13)
    assert await phase(s) == "landed"
    assert "it's down already" in (await refused(s, "undo that", "undo")).lower()
    assert "it's down already" in (await refused(s, "hold it", "hold")).lower()


async def test_a_hold_onto_another_citys_midnight(s: Scenario) -> None:
    said = await tell(
        s, "Erin", "hold it half an hour, she's still in the bath", "hold", minutes=30
    )
    assert said == ("Held. It drops at 7:30 pm now, and the wall says it's midnight in St. John's.")
    assert "St. John's" in banner(await page(s))
    # and while it waits: from when it would land if it were sent now
    await to(s, 19, 35, 20)
    assert ASKED in s.inbox("Erin")
    assert "drops at 7:46 pm" in await tell(s, "Erin", "not yet, hold it", "hold")
    await to(s, 19, 40)
    assert s.inbox("Erin").count(ASKED) == 1
    await to(s, 19, 45)
    assert s.inbox("Erin").count(ASKED) == 2  # again, at the new time


async def test_two_answer_at_once(s: Scenario) -> None:
    await to(s, 18, 50)
    erin, husband = s.last_buttons("Erin"), s.last_buttons("Husband")
    assert erin == husband
    await s.tap("Erin", "Hold 10 min")
    [said] = await s.tap("Husband", "Hold 10 min")  # his screen still had it
    assert said == "That's been answered already: it drops at 7:10 pm."
    drop = new_year(s).side.drop()
    assert drop is not None and drop.at == eve(19, 10)


async def test_leave_it(s: Scenario) -> None:
    await to(s, 18, 50)
    assert await s.tap("Erin", "Leave it") == ["I'll ask before it starts down."]
    assert s.last_buttons("Husband") == ["Hold 10 min", "Leave it"]


async def test_each_can_be_undone(s: Scenario) -> None:
    await tell(s, "Erin", "drop the ball at 7:45", "set", at="19:45")
    assert new_year(s).settings().drops_at == "19:45"
    assert (await tell(s, "Erin", "undo that", "undo")) == (
        "Taken back. It drops at 7 pm. That's midnight in Rio de Janeiro."
    )
    assert new_year(s).settings().drops_at == "19:00"
    assert "nothing to take back" in await refused(s, "undo", "undo")

    said = await tell(s, "Erin", "skip it, no early ball this year", "call_off")
    assert said == (
        "Called off. The early ball doesn't drop tonight. The one at midnight still does."
    )
    assert banner(await page(s)) == ""  # and no countdown to midnight in its place
    assert (await tell(s, "Husband", "oops, take it back", "undo")).startswith("Taken back.")

    await to(s, 18, 59, 10)
    await s.tap("Erin", "Send it down")
    await to(s, 18, 59, 40)
    assert await phase(s) == "falling"
    assert "on its way down" in await refused(s, "hold it", "hold")
    assert (await s.tap("Erin", "Undo"))[0].startswith("Taken back.")
    assert await phase(s) == "waiting"
    await to(s, 18, 59, 55)
    assert s.inbox("Husband").count(ASKED) == 2  # back at the top, and asked again


async def test_nobody_answers(s: Scenario) -> None:
    await to(s, 18, 59)
    await to(s, 19, 58)
    assert await phase(s) == "waiting"
    await to(s, 19, 59)
    assert await page(s, LAYER) == "" or ball(await page(s, LAYER)) is None
    assert banner(await page(s)) == ""
    assert "no early ball drop" in await refused(s, "send it down", "send_down")
    assert "let go" in new_year(s).told()


async def test_waiting_off(s: Scenario) -> None:
    chosen(s, wait_for_word=False)
    await to(s, 18, 50)
    assert TOLD in s.inbox("Erin")
    assert await s.tap("Erin", "Leave it") == ["It drops on time, then."]
    await to(s, 18, 59, 10)
    assert ASKED not in s.inbox("Erin")
    assert await phase(s) == "falling"
    # what's set from now on doesn't move it
    chosen(s, drops_at="20:00")
    await to(s, 19, 0, 10)
    assert await phase(s) == "landed"


async def test_a_restart_while_it_waits(s: Scenario) -> None:
    await tell(s, "Erin", "hold it", "hold")
    await to(s, 19, 9, 30)
    again = NewYear(s.app.services)  # what was said is kept, not remembered
    drop = again.side.drop()
    assert drop is not None and drop.at == eve(19, 10)
    await again.side.watch()
    assert s.inbox("Erin").count(ASKED) == 1


async def test_another_time_set_on_the_page_ends_a_hold(s: Scenario) -> None:
    await tell(s, "Erin", "hold it", "hold")
    chosen(s, drops_at="20:00")
    drop = new_year(s).side.drop()
    assert drop is not None and drop.at == eve(20)


async def test_what_cant_be(s: Scenario) -> None:
    assert "near midnight" in await refused(s, "drop it at 11:59 pm", "set", at="23:59")
    assert "gone by" in await refused(s, "drop it at 4", "set", at="16:00")
    await to(s, 18)
    chosen(s, drops_at="23:00")
    said = await refused(s, "hold it an hour", "hold", minutes=60)
    assert "run into midnight" in said
    s.primary.queue_tool_call("ball_drop", {"action": "set", "at": "sometime"})
    s.primary.queue_text("What time should the ball drop?")
    assert "What time" in " ".join(await s.say("Erin", "set the ball drop"))


async def test_other_days(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with with_new_year(family, fake_telegram, wait_for_word=True) as s:  # October
        said = await tell(s, "Erin", "drop the ball at 8 for the kids", "set", at="20:00")
        assert said == "Yes. The children's ball drops on the wall at 8 pm on December 31."
        assert "December 31" in await refused(s, "hold it", "hold")
        assert await tell(s, "Erin", "undo that", "undo") == (
            "Taken back. The children's ball drops at 7 pm on December 31."
        )
        go(eve(18, 50, day=30))
        await s.run_periodic("new_year.word")
        assert s.inbox("Erin")[-1].startswith("Taken back.")


async def test_nothing_they_didnt_ask_for_is_done_without_a_yes(s: Scenario) -> None:
    s.primary.queue_tool_call("ball_drop", {"action": "call_off"})
    s.primary.queue_text("I've asked.")
    await s.say("Erin", "What's happening tonight?")
    assert not new_year(s).word().off


async def test_none_of_it_is_on_the_wall(s: Scenario, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    member = s.member("Erin")

    def sheet() -> list[str]:
        return [x.text for x in wall_talk.lines(s.app.services, member, new_year(s).zone())]

    await s.say("Erin", "hello")
    before = sheet()
    await tell(s, "Erin", "hold it 17 minutes, the zeppelin's loose", "hold", minutes=17)
    s.primary.queue_tool_call("when_ball_drops", {})
    s.primary.queue_text("!")
    assert "7:17 pm" in (await s.say("Erin", "when does the ball drop?"))[0]
    await to(s, 19, 7)
    await s.tap("Erin", "Leave it")
    assert sheet() == before
    async with web_client(s) as client:
        await frame(s, client)
        paths = ["/wall", VIEW, LAYER, "/wall/new-year/ball", "/wall/part/new_year",
                 f"/wall/talk?member={member.id}", f"/wall/talk/lines?member={member.id}",
                 f"/wall/view/person/{member.id}", "/wall/view/together"]  # fmt: skip
        for path in paths:
            shown = html.unescape((await client.get(path)).text)
            for word in ("7:17", "19:17", "held", "zeppelin", "Hold 10"):
                assert word not in shown, (path, word)
    assert "zeppelin" not in caplog.text


async def test_said_at_the_wall_it_is_answered_in_their_chat(s: Scenario) -> None:
    erin = s.member("Erin")
    s.primary.queue_tool_call("ball_drop", {"action": "hold"})
    async with web_client(s) as client:
        await frame(s, client)
        csrf = (await client.get("/wall")).text.split('"X-CSRF-Token": "')[1].split('"')[0]
        await client.post(
            "/wall/talk", data={"csrf": csrf, "member": str(erin.id), "text": "hold the ball"}
        )
        await s.app.services.get(wall_talk.WallChat).settle()
        shown = html.unescape((await client.get(f"/wall/talk/lines?member={erin.id}")).text)
    assert "hold the ball" not in shown and "7:10" not in shown
    assert IN_CHAT in shown
    assert s.inbox("Erin")[-1].startswith("Held. It drops at 7:10 pm")


async def test_a_child_cant_use_it(s: Scenario) -> None:
    child = s.app.store.create_child(
        s.member("Erin"), "Wren", clock.now().date() - timedelta(days=3000),
        guardians=adults(s.app.store),
    )  # fmt: skip
    ctx = ToolContext(s.app.store.get_member(child.id), s.app.services, "send it down")
    with pytest.raises(ToolFailed):
        await ball_drop.handler(ctx, {"action": "send_down"})
    assert "7 pm" not in await when_ball_drops.handler(ctx, {})


# ----- a second drop the same night (0.15.4 dropped once, and no new time moved it) ----------


async def test_a_new_time_after_it_landed_is_a_drop_of_its_own(s: Scenario) -> None:
    """New Year's Eve 2026: it landed at 6:30, and 7:15 set on the page did nothing."""
    chosen(s, wait_for_word=False, drops_at="18:30")
    await to(s, 18, 20)
    await to(s, 18, 29, 30)
    await to(s, 18, 30, 10)
    first = ball(await page(s, LAYER))
    assert first is not None and first["phase"] == "landed"
    chosen(s, drops_at="19:15")
    await to(s, 18, 30, 30)
    assert await phase(s) == "landed"  # the one being celebrated finishes first
    await to(s, 18, 40)
    assert banner(await page(s)).endswith("In 35 min")
    assert NewYearWall(new_year(s)).hides_clock(clock.now())  # and the real time doesn't come back
    told = s.inbox("Erin").count(TOLD)
    await to(s, 19, 5)
    assert s.inbox("Erin").count(TOLD) == told + 1
    await to(s, 19, 14, 30)
    second = ball(await page(s, LAYER))
    assert second is not None and second["phase"] == "falling"
    assert second["id"] != first["id"]  # a frame that closed the first opens this one
    await to(s, 19, 15, 10)
    assert await phase(s) == "landed"
    await to(s, 19, 30)
    assert banner(await page(s)) == ""


async def test_the_clock_stays_hidden_before_a_much_later_second_one(s: Scenario) -> None:
    chosen(s, wait_for_word=False, drops_at="18:30")
    await to(s, 18, 29, 30)
    await to(s, 18, 36)
    chosen(s, drops_at="21:00")
    await to(s, 18, 40)
    assert NewYearWall(new_year(s)).hides_clock(clock.now())


@pytest.mark.parametrize("at", ["18:30", "18:00", "18:38", "23:59"])
async def test_what_isnt_a_second_one(s: Scenario, at: str) -> None:
    """The same time, one gone by, and one too near midnight."""
    chosen(s, wait_for_word=False, drops_at="18:30")
    await to(s, 18, 29, 30)
    await to(s, 18, 40)
    chosen(s, drops_at=at)
    await to(s, 18, 41)
    assert banner(await page(s)) == "" and await phase(s) == ""
    assert new_year(s).told_child() == "It's come down already. Happy New Year!"


async def test_sent_down_early_it_doesnt_drop_again_at_its_time(s: Scenario) -> None:
    await to(s, 18, 30)
    assert "Down it comes" in await tell(s, "Erin", "send it down now", "send_down")
    await to(s, 18, 40)
    assert banner(await page(s)) == ""
    await to(s, 19, 0)
    assert await phase(s) == ""


async def test_a_second_one_set_in_chat_and_taken_back(s: Scenario) -> None:
    chosen(s, wait_for_word=False, drops_at="18:30")
    await to(s, 18, 29, 30)
    await to(s, 18, 31)
    assert "fireworks are still going" in await refused(s, "again at 7:15", "set", at="19:15")
    await to(s, 18, 40)
    said = await tell(s, "Erin", "Do the ball again at 7:15", "set", at="19:15")
    assert said.startswith("Yes. June's ball drops on the wall at 7:15 pm.")
    assert banner(await page(s)).endswith("In 35 min")
    assert await tell(s, "Erin", "undo that", "undo") == (
        "Taken back. The early ball doesn't drop again tonight."
    )
    await to(s, 18, 41)
    assert banner(await page(s)) == ""
