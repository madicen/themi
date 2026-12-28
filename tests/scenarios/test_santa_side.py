"""SN3: the grown-ups' side of Christmas Eve, in their own chats and never on the wall: his
jobs, whether he should wait, and the word that he's been."""

from __future__ import annotations

import html
import logging
from collections.abc import AsyncIterator

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.travel import FakeTravel
from tests.fixtures.family import SeededFamily, adults
from tests.fixtures.santa import eve, go, with_santa
from tests.fixtures.web import web_client
from tests.integration.test_wall_screen import frame, words
from tests.scenarios.harness import Scenario
from themi import clock
from themi.core.tools import ToolContext, ToolFailed
from themi_home import keys, wall_talk
from themi_home.santa import Santa
from themi_home.santa_side import ASKED, IN_CHAT, NO_JOBS_NOW, NOT_NOW, SantaSide, santa_jobs


@pytest.fixture
async def s(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_travel: FakeTravel
) -> AsyncIterator[Scenario]:
    async with with_santa(family, fake_telegram, fake_travel) as scenario:
        go(eve(15))
        yield scenario


def santa(s: Scenario) -> Santa:
    return s.app.services.get(keys.santa)


def side(s: Scenario) -> SantaSide:
    return santa(s).side


async def tell(s: Scenario, name: str, text: str, tool: str, **arguments: object) -> list[str]:
    s.primary.queue_tool_call(tool, arguments)
    return await s.say(name, text)  # one model call: the words are Themi's own


async def refused(s: Scenario, text: str, tool: str, **arguments: object) -> list[str]:
    s.primary.queue_tool_call(tool, arguments)
    s.primary.queue_text("Sorry!")
    return await s.say("Erin", text)


async def job(s: Scenario, name: str, text: str, action: str, what: str, who: str = "") -> str:
    [said] = await tell(s, name, text, "santa_job", action=action, what=what, who=who)
    return said


async def night(s: Scenario, name: str, text: str, action: str) -> str:
    [said] = await tell(s, name, text, "santa_night", action=action)
    return said


async def to(s: Scenario, *when: int, day: int = 24, jobs: bool = True) -> None:
    go(eve(*when, day=day))
    if jobs:
        await s.run_periodic("santa.evening")
        await s.run_periodic("santa.word")


async def wall_words(s: Scenario) -> str:
    async with web_client(s) as client:
        await frame(s, client)
        return html.unescape(words((await client.get("/wall")).text))


def sheet(s: Scenario, name: str) -> list[str]:
    member = s.member(name)
    return [x.text for x in wall_talk.lines(s.app.services, member, santa(s).zone())]


async def test_the_evening_from_start_to_finish(s: Scenario) -> None:
    said = await job(s, "Erin", "Santa's bringing the train set, it's in the garage", "add",
                     "The train set, in the garage")  # fmt: skip
    assert said == "On Santa's side: the train set, in the garage. Nobody has it yet."
    await job(s, "Husband", "the stockings need filling", "add", "The stockings")

    await to(s, 18, 55)
    assert not any("On his side" in t for t in s.inbox("Husband"))
    await to(s, 19, 5)
    for name, other in (("Erin", "Husband"), ("Husband", "Erin")):
        told = s.inbox(name)[-1]
        assert told == (
            "Santa's due at ours around 11:45 pm. On his side:\n"
            "• The train set, in the garage: nobody yet\n• The stockings: nobody yet\n"
            f"This stays in your chat and {other}'s, off the wall."
        )
    sent = len(s.inbox("Erin"))
    await to(s, 19, 10)
    assert len(s.inbox("Erin")) == sent  # once

    assert await s.tap("Erin", "I've got: The stockings") == ["Yours: The stockings."]
    [edit] = s.edits("Husband")[-1:]
    assert "The stockings: Erin" in edit["text"]
    assert "I've got: The stockings" not in str(edit["reply_markup"])
    assert "I've got: The train set" in str(edit["reply_markup"])

    assert await night(s, "Husband", "She's still up, can he be late?", "hold") == (
        "He'll wait, circling Denver, till one of you sends him on."
    )
    await to(s, 23, 50)
    assert "Shall he come" not in str(s.inbox("Erin"))  # somebody has said something
    assert "Circling Denver" in await wall_words(s)
    await to(s, 0, 5, day=25)
    assert await night(s, "Erin", "She's asleep, send him on", "send_on") == (
        "He's on his way from Denver. He'll be at ours around 12:25 am."
    )
    await to(s, 0, 26, day=25)
    assert santa(s).told() == "Santa's at our house."
    assert await night(s, "Husband", "He's been", "been") == (
        "He's been, around 12:25 am. The wall can say so in the morning."
    )


async def test_asked_once_at_his_time_and_not_yet(s: Scenario) -> None:
    await to(s, 23, 40)
    assert ASKED not in s.inbox("Erin")
    await to(s, 23, 46)
    await to(s, 23, 50)
    for name in ("Erin", "Husband"):
        assert s.inbox(name).count(ASKED) == 1
        assert s.last_buttons(name) == ["Send him on", "Not yet"]
    assert await s.tap("Erin", "Not yet") == [
        "He'll wait, circling Denver, till one of you sends him on."
    ]
    assert s.last_buttons("Erin") == ["Send him on", "Undo"]
    await to(s, 0, 20, day=25)
    assert s.inbox("Husband").count(ASKED) == 1
    assert await s.tap("Husband", "Send him on") == [
        "He's on his way from Denver. He'll be at ours around 12:40 am."
    ]
    # the other grown-up answers after: he's on his way already
    assert await s.tap("Erin", "Send him on") == [
        "He's been sent on already. He's due at ours around 12:40 am."
    ]
    await to(s, 0, 45, day=25)
    assert await s.tap("Husband", "He's been") == [
        "He's been, around 12:40 am. The wall can say so in the morning."
    ]


async def test_each_can_be_undone(s: Scenario) -> None:
    await to(s, 23, 46)
    await night(s, "Erin", "can he wait a bit?", "hold")
    assert (await night(s, "Erin", "undo that", "undo")).startswith("Taken back. He's due at ours")
    await s.tap("Erin", "Send him on")
    assert santa(s).word().sent_at is not None
    assert (await s.tap("Erin", "Undo"))[0].startswith("Taken back.")
    assert santa(s).word().sent_at is None
    await night(s, "Husband", "he's been!", "been")
    assert santa(s).night().been is not None
    await night(s, "Husband", "oops, take that back", "undo")
    assert santa(s).night().been is None
    assert "nothing to take back" in str(await refused(s, "undo", "santa_night", action="undo"))

    await job(s, "Erin", "add the stockings", "add", "The stockings")
    assert await job(s, "Erin", "stockings are done", "done", "stockings") == "Done: The stockings."
    assert await job(s, "Erin", "not done actually", "not_done", "stockings") == (
        "Open again: The stockings."
    )
    await job(s, "Erin", "forget the stockings", "remove", "stockings")
    assert side(s).jobs() == []
    await job(s, "Erin", "no, put them back", "put_back", "stockings")
    assert [j.what for j in side(s).jobs()] == ["The stockings"]


async def test_nothing_they_didnt_ask_for_is_done_without_a_yes(s: Scenario) -> None:
    s.primary.queue_tool_call("santa_night", {"action": "been"})
    s.primary.queue_text("I've asked.")
    await s.say("Erin", "Where's Santa?")
    assert santa(s).word().been_at is None


async def test_a_restart_and_an_arrival_after_midnight(s: Scenario) -> None:
    s.app.store.set_household_value("santa", "arrival", "00:30")
    await to(s, 23, 50)
    assert ASKED not in s.inbox("Erin")
    await to(s, 0, 31, day=25)
    assert ASKED in s.inbox("Erin")
    await night(s, "Erin", "not yet, he should wait", "hold")
    again = Santa(s.app.services)  # what he's been told is kept, not remembered
    assert again.word().held_at is not None
    assert again.told().startswith("Santa's circling Denver")


async def test_too_late_to_ask(s: Scenario) -> None:
    await to(s, 3, day=25)
    assert ASKED not in s.inbox("Erin")


async def test_with_waiting_off_he_comes_by_the_clock(s: Scenario) -> None:
    s.app.store.set_household_value("santa", "wait_for_word", False)
    await to(s, 23, 50)
    assert ASKED not in s.inbox("Erin")
    assert santa(s).told().endswith("Santa's at our house.")
    assert santa(s).night().been is not None


async def test_no_jobs_no_message(s: Scenario) -> None:
    await to(s, 19, 5)
    assert not any("On his side" in t for t in s.inbox("Erin"))


async def test_only_in_december_and_only_on_the_night(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_santa(family, fake_telegram) as s:  # October
        said = await refused(s, "add the stockings", "santa_job", action="add", what="stockings")
        assert NO_JOBS_NOW in said[0]
        said = await refused(s, "can he be late", "santa_night", action="hold")
        assert NOT_NOW in said[0]


async def test_none_of_it_is_on_the_wall_or_in_a_log(
    s: Scenario, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    await s.say("Erin", "hello")
    before = sheet(s, "Erin")
    await job(s, "Erin", "Santa's bringing the zeppelin, it's in the garage", "add",
              "The zeppelin, in the garage")  # fmt: skip
    await to(s, 19, 5)
    await s.tap("Erin", "I've got: The zeppelin, in the garage")
    await tell(s, "Erin", "what's left on the zeppelin side?", "santa_jobs")
    assert "zeppelin" in s.inbox("Erin")[-1]
    assert sheet(s, "Erin") == before
    assert sheet(s, "Husband") == []
    page = await wall_words(s)
    assert "zeppelin" not in page
    async with web_client(s) as client:
        await frame(s, client)
        who = s.member("Erin").id
        for path in ("columns", "note", "today", "smalls", "night", "santa"):
            assert "zeppelin" not in (await client.get(f"/wall/part/{path}")).text
        for path in (f"/wall/talk?member={who}", f"/wall/talk/lines?member={who}",
                     f"/wall/view/person/{who}", "/wall/view/together", "/wall/view/santa",
                     "/wall/santa/way"):  # fmt: skip
            assert "zeppelin" not in (await client.get(path)).text, path
    assert "zeppelin" not in caplog.text


async def test_said_at_the_wall_it_is_answered_in_their_chat(s: Scenario) -> None:
    erin = s.member("Erin")
    s.primary.queue_tool_call("santa_job", {"action": "add", "what": "The zeppelin", "who": "me"})
    async with web_client(s) as client:
        await frame(s, client)
        page = (await client.get("/wall")).text
        csrf = page.split('"X-CSRF-Token": "')[1].split('"')[0]
        await client.post(
            "/wall/talk",
            data={"csrf": csrf, "member": str(erin.id), "text": "I'll do the zeppelin"},
        )
        await s.app.services.get(wall_talk.WallChat).settle()
        shown = (await client.get(f"/wall/talk/lines?member={erin.id}")).text
    assert "zeppelin" not in shown
    assert IN_CHAT in html.unescape(shown)
    assert s.inbox("Erin")[-1] == "On Santa's side: the zeppelin. Erin has it."


async def test_a_child_cant_use_them(s: Scenario) -> None:
    child = s.app.store.create_child(
        s.member("Erin"),
        "Wren",
        clock.now().date().replace(year=2018),
        guardians=adults(s.app.store),
    )
    ctx = ToolContext(s.app.store.get_member(child.id), s.app.services, "what's left for Santa?")
    with pytest.raises(ToolFailed):
        await santa_jobs.handler(ctx, {})


async def test_jobs_are_never_tasks(s: Scenario) -> None:
    await job(s, "Erin", "add the stockings", "add", "The stockings")
    assert s.app.services.get(keys.taskboard).open_for(s.member("Erin")) == []
