"""IN20b: the Discord channel against a local fake of Discord, over real HTTP and a real
WebSocket."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any

import pytest

from tests.fakes.discord_api import (
    ERIN,
    HOME_CHANNEL,
    HUSBAND,
    SECRET_CHANNEL,
    SERVER,
    STRANGER,
    THEMI,
    TOKEN,
    FakeDiscord,
)
from tests.fixtures.family import SeededFamily
from themi import clock
from themi.accounts import SYSTEM, Member
from themi.channels.buttons import ALREADY_HANDLED_TEXT, NOT_YOURS_TEXT
from themi.channels.channel_set import ChannelSet
from themi.channels.discord import (
    BAD_CODE_TEXT,
    GROUP_ADMIN_ONLY_TEXT,
    GROUP_CANT_WRITE_TEXT,
    GROUP_UNLINKED_TEXT,
    NAME,
    NOT_HERE_TEXT,
    NOT_PAIRED_TEXT,
    WRONG_TOKEN_TEXT,
    DiscordChannel,
)
from themi.channels.events import Button, InboundEvent, MaybeSent, Unreachable
from themi.channels.surfaces import DISCORD_FIRST
from themi.standard.discord import DiscordModule
from themi.storage import migrations
from themi.storage.secrets import Secret

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40


class NoSleep:
    def __init__(self) -> None:
        self.waits: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.waits.append(seconds)
        await asyncio.sleep(0)


class Heard:
    """What the channel hands on."""

    def __init__(self) -> None:
        self.events: list[InboundEvent] = []

    async def handle(self, event: InboundEvent, channel: Any) -> None:
        self.events.append(event)

    @property
    def texts(self) -> list[str]:
        return [e.text for e in self.events]


class Setup:
    def __init__(self, family: SeededFamily, fake: FakeDiscord, token: str = TOKEN) -> None:
        assert DiscordModule.migrations is not None
        migrations.apply_track(family.db, NAME, DiscordModule.migrations)
        self.family = family
        self.fake = fake
        self.sleep = NoSleep()
        self.heard = Heard()
        self.told: list[tuple[str, str]] = []
        self.stopped: list[str] = []
        self.channel = DiscordChannel.from_token(
            family.store, Secret(token), base_url=fake.base_url, sleep=self.sleep
        )
        self.channel.handler = self.heard
        self.channel.tell_admins = self._tell
        self.channel.stopped_for_good = self.stopped.append
        self.channel.user_id = THEMI

    async def _tell(self, about: str, words: str) -> None:
        self.told.append((about, words))

    def pair(self, member: Member, user: str) -> Member:
        self.family.store.set_identity(member.id, NAME, user)
        return self.family.store.get_member(member.id)

    async def said(self, message: dict[str, Any]) -> None:
        await self.channel.dispatch("MESSAGE_CREATE", message)

    async def pressed(self, interaction: dict[str, Any]) -> list[str]:
        """A tap or a command, acknowledged and handled: what only they see of the answer."""
        await self.channel.acknowledge(interaction)
        await self.channel.dispatch("INTERACTION_CREATE", interaction)
        return [
            c.body["content"]
            for c in self.fake.answers(interaction)
            if isinstance(c.body, dict) and "content" in c.body
        ]

    @asynccontextmanager
    async def running(self) -> AsyncIterator[None]:
        stop = asyncio.Event()
        task = asyncio.create_task(self.channel.run(stop))
        try:
            await until(lambda: self.fake.connected or task.done())
            yield
        finally:
            stop.set()
            await asyncio.wait_for(task, 10)


async def until(true: Callable[[], object], seconds: float = 5) -> None:
    for _ in range(int(seconds / 0.01)):
        if true():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("it never happened")


@pytest.fixture
async def on(family: SeededFamily, fake_discord: FakeDiscord) -> AsyncIterator[Setup]:
    setup = Setup(family, fake_discord)
    yield setup
    await setup.channel.stop()


@pytest.fixture
def erin(on: Setup) -> Member:
    return on.pair(on.family.erin, ERIN)


# ----- IN20b1: sending --------------------------------------------------------------------


async def test_a_message_goes_to_their_direct_messages(on: Setup, erin: Member) -> None:
    first = await on.channel.send_text(erin, "Tea at 3? *maybe*")
    second = await on.channel.send_text(erin, "And https://a.test", link_preview=False)
    assert DISCORD_FIRST < first < second
    assert on.fake.texts(ERIN) == ["Tea at 3? *maybe*", "And https://a.test"]
    assert len(on.fake.calls("POST", "/users/@me/channels")) == 1  # opened once
    plain, quiet = on.fake.posts(ERIN)
    assert "flags" not in plain and quiet["flags"] == 4


async def test_long_text_is_split_with_the_buttons_last_and_edited_whole(
    on: Setup, erin: Member
) -> None:
    long = "\n".join(f"line {i}" for i in range(1200))
    sent = await on.channel.send_text(erin, long, [Button("Ok", "test")])
    posts = on.fake.posts(ERIN)
    assert len(posts) == 3 and "\n".join(on.fake.texts(ERIN)) == long
    assert [bool(p["components"]) for p in posts] == [False, False, True]
    # a reaction on the first part is on the message
    await on.channel.dispatch("MESSAGE_REACTION_ADD", on.fake.react(ERIN, "👍", posts[0]["id"]))
    reaction = on.heard.events[-1].reaction
    assert reaction is not None and reaction.message_id == sent
    await on.channel.edit_text(erin, sent, "Short now")
    assert on.fake.texts(ERIN) == ["Short now"]
    assert on.fake.posts(ERIN)[0]["id"] == posts[-1]["id"]
    await on.channel.edit_text(erin, sent, "x" * 9000)  # there's room for one message only
    assert on.fake.texts(ERIN)[0].endswith("…")


async def test_an_answer_that_never_came_doesnt_post_twice(on: Setup, erin: Member) -> None:
    on.fake.lose_answer("POST", "/messages", times=2)
    await on.channel.send_text(erin, "Once")
    assert on.fake.texts(ERIN) == ["Once"] and len(on.sleep.waits) == 2


async def test_discord_being_away_is_no_refusal(on: Setup, erin: Member) -> None:
    on.fake.fail("POST", "/messages", 503, times=3)
    with pytest.raises(Unreachable):
        await on.channel.send_text(erin, "Hello")
    assert not issubclass(Unreachable, MaybeSent)


async def test_a_rate_limit_waits_as_long_as_it_says(on: Setup, erin: Member) -> None:
    on.fake.fail("POST", "/messages", 429, retry_after=1.5)
    await on.channel.send_text(erin, "Hello")
    assert on.sleep.waits == [1.5] and on.fake.texts(ERIN) == ["Hello"]


async def test_someone_who_left_the_server_is_written_to_elsewhere(on: Setup, erin: Member) -> None:
    clock.freeze(clock.now())
    channels = ChannelSet()
    channels.add(NAME, on.channel)
    assert channels.surfaces(erin) == [NAME]
    on.fake.state.in_server.remove(ERIN)
    for _ in range(2):
        with pytest.raises(Exception, match="50278"):
            await on.channel.send_text(erin, "Hello")
    assert channels.surfaces(erin) == []
    ((about, words),) = on.told  # once
    assert about == f"unreachable:{erin.id}" and erin.name in words
    clock.advance(timedelta(days=1, minutes=1))
    assert channels.surfaces(erin) == [NAME]  # tried again, in case
    on.channel.handler = on.heard
    on.fake.state.in_server.add(ERIN)
    await on.said(on.fake.dm(ERIN, "I'm back"))
    assert channels.surfaces(erin) == [NAME]


async def test_a_telegram_message_is_never_looked_for_on_discord(on: Setup, erin: Member) -> None:
    channels = ChannelSet()
    telegram: Any = type("Telegram", (), {"handler": None})()
    channels.add(NAME, on.channel)
    channels.add("telegram", telegram)
    assert channels.channel_of(erin, 1234) is telegram
    assert channels.channel_of(erin, DISCORD_FIRST + 5) is on.channel


# ----- IN20b1: receiving and pairing ------------------------------------------------------


async def test_someone_new_pairs_with_a_code(on: Setup) -> None:
    code = on.family.store.create_invite(SYSTEM, on.family.erin.id)
    await on.said(on.fake.dm(ERIN, f" {code.lower()} "))
    assert on.family.store.identity(on.family.erin.id, NAME) == ERIN
    assert on.fake.texts(ERIN) == ["Hi Erin! You're connected to Themi here in Discord."]
    await on.said(on.fake.dm(ERIN, "hello", reply_to=on.fake.posts(ERIN)[0]["id"]))
    (event,) = on.heard.events
    assert (event.text, event.member.id) == ("hello", on.family.erin.id)
    assert event.reply_to_message_id is not None


async def test_a_stranger_gets_one_line_and_then_none(
    on: Setup, caplog: pytest.LogCaptureFixture
) -> None:
    clock.freeze(clock.now())
    caplog.set_level(logging.DEBUG)
    await on.said(on.fake.dm(STRANGER, "my private words"))
    await on.said(on.fake.dm(STRANGER, "ABCD-1234"))
    for _ in range(5):
        await on.said(on.fake.dm(STRANGER, "hello?"))
    assert on.fake.texts(STRANGER) == [NOT_PAIRED_TEXT, BAD_CODE_TEXT] + [NOT_PAIRED_TEXT] * 3
    assert on.heard.events == [] and "private words" not in caplog.text
    clock.advance(timedelta(hours=1, minutes=1))
    await on.said(on.fake.dm(STRANGER, "hello?"))
    assert len(on.fake.texts(STRANGER)) == 6


async def test_bots_and_discords_own_notices_are_left_alone(on: Setup, erin: Member) -> None:
    await on.said(on.fake.dm(THEMI, "me"))
    await on.said(on.fake.dm(ERIN, "") | {"type": 6})
    assert on.heard.events == []


async def test_the_test_button(on: Setup) -> None:
    def module(token: str) -> DiscordModule:
        return DiscordModule(Secret(token), base_url=on.fake.base_url)

    good = module(TOKEN)
    assert await good.check() is None and good.found == "in the server Home"
    wrong = await module("wrong").check()
    assert wrong is not None and "doesn't know that token" in wrong
    on.fake.state.servers = []
    alone = await module(TOKEN).check()
    assert alone is not None and "client_id=9000" in alone and "isn't in a server" in alone


# ----- IN20b1: the connection ---------------------------------------------------------------


async def test_a_dropped_connection_resumes_and_misses_nothing(on: Setup, erin: Member) -> None:
    async with on.running():
        on.fake.push("MESSAGE_CREATE", on.fake.dm(ERIN, "one"))
        await until(lambda: on.heard.texts == ["one"])
        await until(lambda: on.fake.state.beats > 1)
        on.fake.drop()
        on.fake.push("MESSAGE_CREATE", on.fake.dm(ERIN, "two"))  # while it's away
        await until(lambda: on.heard.texts == ["one", "two"])
        await until(lambda: on.fake.connected)
        on.fake.ask_to_reconnect()
        await until(lambda: on.fake.connected)
        on.fake.push("MESSAGE_CREATE", on.fake.dm(ERIN, "three"))
        await until(lambda: on.heard.texts == ["one", "two", "three"])
    assert on.fake.state.sign_ins == ["identify", "resume", "resume"]


async def test_after_a_fresh_sign_in_what_was_missed_is_handled_once(
    on: Setup, erin: Member
) -> None:
    await on.said(on.fake.dm(ERIN, "before"))
    old = (clock.now() - timedelta(days=2)).isoformat()
    on.fake.dm(ERIN, "from days ago", at=old)
    on.fake.dm(ERIN, "missed one")
    missed = on.fake.dm(ERIN, "missed two")
    async with on.running():
        await until(lambda: "missed two" in on.heard.texts)
        on.fake.push("MESSAGE_CREATE", missed)  # Discord says it again
        on.fake.push("MESSAGE_CREATE", on.fake.dm(ERIN, "now"))
        await until(lambda: "now" in on.heard.texts)
    assert on.heard.texts == ["before", "missed one", "missed two", "now"]


async def test_a_session_discord_wont_resume_starts_afresh(on: Setup, erin: Member) -> None:
    async with on.running():
        on.fake.state.invalid_next = [False]
        on.fake.drop()
        await until(lambda: on.fake.state.sign_ins == ["identify", "resume", "identify"])
        await until(lambda: on.fake.connected)
        on.fake.push("MESSAGE_CREATE", on.fake.dm(ERIN, "hello"))
        await until(lambda: on.heard.texts == ["hello"])


async def test_a_silent_connection_is_replaced(on: Setup) -> None:
    async with on.running():
        on.fake.state.answers_beats = False
        await until(lambda: "resume" in on.fake.state.sign_ins)
        on.fake.state.answers_beats = True


async def test_out_of_sign_ins_it_waits_for_more(on: Setup) -> None:
    on.fake.state.sign_ins_left = 0
    async with on.running():
        assert on.sleep.waits == [5.0]


@pytest.mark.parametrize("how", ["token", "permissions"])
async def test_a_refusal_for_good_stops_trying_and_says_so(
    family: SeededFamily, fake_discord: FakeDiscord, how: str
) -> None:
    on = Setup(family, fake_discord, token="wrong" if how == "token" else TOKEN)
    if how == "permissions":
        fake_discord.state.close_next = [4014]
    await on.channel.start()  # says nothing worse than a warning: the others start
    stop = asyncio.Event()
    task = asyncio.create_task(on.channel.run(stop))
    await until(lambda: on.told)
    assert not task.done()  # the rest of Themi carries on
    await asyncio.sleep(0.05)
    assert len(on.told) == 1 and on.stopped == [on.told[0][1]]
    assert (on.told[0][1] == WRONG_TOKEN_TEXT) is (how == "token")
    assert len(fake_discord.state.sign_ins) == (0 if how == "token" else 1)
    stop.set()
    await asyncio.wait_for(task, 5)
    await on.channel.stop()


# ----- IN20b2: buttons and commands ---------------------------------------------------------


async def test_a_tap_is_acknowledged_before_the_work_ahead_of_it(on: Setup, erin: Member) -> None:
    await on.channel.send_text(erin, "Feed the cat?", [Button("Done", "task", {"id": 4})])
    message, value = on.fake.button(ERIN, "Done")
    busy, free = asyncio.Event(), asyncio.Event()

    class Slow(Heard):
        async def handle(self, event: InboundEvent, channel: Any) -> None:
            await super().handle(event, channel)
            if event.kind == "text":
                busy.set()
                await free.wait()

    slow = on.channel.handler = Slow()
    async with on.running():
        on.fake.push("MESSAGE_CREATE", on.fake.dm(ERIN, "think hard"))
        await asyncio.wait_for(busy.wait(), 5)
        tap = on.fake.tap(ERIN, value, message)
        on.fake.push("INTERACTION_CREATE", tap)
        await until(lambda: tap["token"] in on.fake.state.acknowledged)
        assert len(slow.events) == 1
        free.set()
        await until(lambda: len(slow.events) == 2)
    press = slow.events[1].button
    assert press is not None
    assert (press.label, press.kind, press.payload) == ("Done", "task", {"id": 4})


async def test_someone_elses_button_and_an_old_one(on: Setup, erin: Member) -> None:
    on.pair(on.family.husband, HUSBAND)
    await on.channel.send_text(erin, "Feed the cat?", [Button("Done", "task")])
    message, value = on.fake.button(ERIN, "Done")
    assert await on.pressed(on.fake.tap(HUSBAND, value, message)) == [NOT_YOURS_TEXT]
    assert await on.pressed(on.fake.tap(ERIN, value, message)) == []
    assert await on.pressed(on.fake.tap(ERIN, value, message)) == [ALREADY_HANDLED_TEXT]
    assert len(on.heard.events) == 1


async def test_commands_are_discords_own_and_the_thinking_line_goes(
    on: Setup, erin: Member
) -> None:
    await on.channel.publish_commands([("pause", "Hold messages"), ("not-ok!", "x")])
    (published,) = on.fake.calls("PUT", "/commands")
    assert [(c["name"], c["description"]) for c in published.body] == [("pause", "Hold messages")]
    command = on.fake.slash(ERIN, "pause", "nudges until noon")
    assert await on.pressed(command) == []
    assert on.heard.texts == ["/pause nudges until noon"]
    assert on.fake.answers(command)[-1].method == "DELETE"
    assert await on.pressed(on.fake.slash(STRANGER, "pause")) == [NOT_PAIRED_TEXT]


async def test_the_menu_failing_doesnt_stop_the_others(on: Setup) -> None:
    on.fake.fail("PUT", "/commands", 500, times=3)
    await on.channel.publish_commands([("pause", "Hold messages")])


# ----- IN20b3: pictures, files, voice and reactions -------------------------------------------


async def test_a_picture_carries_its_words_and_buttons_and_can_be_edited(
    on: Setup, erin: Member
) -> None:
    sent = await on.channel.send_photo(erin, PNG, "Step 1", buttons=[Button("Next", "step")])
    (message,) = on.fake.posts(ERIN)
    assert on.fake.texts(ERIN) == ["Step 1"] and message["attachments"]
    on.fake.button(ERIN, "Next")  # raises when there is none
    await on.channel.edit_caption(erin, sent, "Step 1, done")
    assert on.fake.texts(ERIN) == ["Step 1, done"]
    edit = on.fake.calls("PATCH")[-1].body
    assert "attachments" not in edit and edit["components"] == []  # the picture stays
    await on.channel.send_document(erin, b"%PDF", "plan.pdf", "The plan")
    assert on.fake.calls("POST", "/messages")[-1].file == b"%PDF"
    with pytest.raises(ValueError, match="too large"):
        await on.channel.send_document(erin, b"0" * (20 * 1024 * 1024 + 1), "big.zip")


async def test_pictures_and_voice_come_in(on: Setup, erin: Member) -> None:
    two = [on.fake.add_file(PNG, "image/png"), on.fake.add_file(b"%PDF", "application/pdf")]
    await on.said(on.fake.dm(ERIN, "these", files=two))
    clip = on.fake.add_file(b"ogg", "audio/ogg; codecs=opus", duration_secs=3.7)
    await on.said(on.fake.dm(ERIN, "", files=[clip]))
    pictures, voice = on.heard.events
    assert [p.data for p in pictures.pictures] == [PNG, b"%PDF"] and pictures.text == "these"
    assert voice.voice is not None
    assert (voice.voice.data, voice.voice.mime_type) == (b"ogg", "audio/ogg")


async def test_a_file_whose_address_ran_out_is_asked_for_again(on: Setup, erin: Member) -> None:
    old = on.fake.add_file(PNG, "image/png")
    message = on.fake.dm(ERIN, "look", files=[old])
    on.fake.state.gone.add(old["id"])
    fresh = on.fake.add_file(PNG, "image/png") | {"id": old["id"]}
    now = message | {"attachments": [fresh]}
    on.fake.state.messages[message["channel_id"]][-1] = now
    await on.said(message)
    assert on.heard.events[0].pictures[0].data == PNG


async def test_a_file_too_big_is_left_out(on: Setup, erin: Member) -> None:
    big = on.fake.add_file(PNG, "image/png") | {"size": 6 * 1024 * 1024}
    lying = on.fake.add_file(b"0" * (5 * 1024 * 1024 + 1), "image/png") | {"size": 10}
    elsewhere = on.fake.add_file(PNG, "image/png") | {"url": "https://evil.test/x"}
    await on.said(on.fake.dm(ERIN, "look", files=[big, lying, elsewhere]))
    (event,) = on.heard.events
    assert event.kind == "text" and event.text == "look"


async def test_reactions_go_both_ways(on: Setup, erin: Member) -> None:
    sent = await on.channel.send_text(erin, "Dinner's at six")
    message = on.fake.posts(ERIN)[0]["id"]
    await on.channel.dispatch("MESSAGE_REACTION_ADD", on.fake.react(ERIN, "❤️", message))
    await on.channel.dispatch("MESSAGE_REACTION_REMOVE", on.fake.react(ERIN, "❤️", message))
    await on.channel.dispatch("MESSAGE_REACTION_ADD", on.fake.react(THEMI, "👀", message))
    added, removed = [e.reaction for e in on.heard.events]
    assert added is not None and (added.added, added.message_id) == (("❤️",), sent)
    assert removed is not None and (removed.added, removed.removed) == ((), ("❤️",))
    await on.channel.react(erin, sent, "👀")
    assert len(on.fake.calls("PUT", "/@me")) == 1
    on.fake.fail("PUT", "/@me", 403, 50013)
    await on.channel.react(erin, sent, "👀")  # not allowed there: left out


# ----- IN20b4: the household's group ----------------------------------------------------------


async def link(on: Setup, channel: str = HOME_CHANNEL) -> dict[str, Any]:
    command = on.fake.slash(ERIN, "familygroup", channel=channel)
    assert await on.pressed(command) == []
    return command


async def test_an_admin_links_a_channel_and_whos_in_it_can_see_it(on: Setup, erin: Member) -> None:
    husband = on.pair(on.family.husband, HUSBAND)
    groups = on.channel.family_group
    await link(on)
    assert groups.is_family(int(HOME_CHANNEL), NAME)
    assert groups.people() == {erin.id, husband.id}
    assert "This is the family group now" in on.fake.in_channel(HOME_CHANNEL)[0]["content"]
    # he leaves the server; Themi hears of it at the next change
    on.fake.state.in_server.remove(HUSBAND)
    await on.channel.dispatch("GUILD_ROLE_UPDATE", {"guild_id": SERVER, "role": {}})
    assert groups.people() == {erin.id}
    assert await on.pressed(on.fake.slash(ERIN, "familygroup", "off", channel=HOME_CHANNEL)) == [
        GROUP_UNLINKED_TEXT
    ]
    assert groups.get() is None
    # a channel only she can see
    on.fake.state.in_server.add(HUSBAND)
    await link(on, SECRET_CHANNEL)
    assert groups.people() == {erin.id}


async def test_only_an_admin_links_it_and_only_where_themi_can_write(
    on: Setup, erin: Member
) -> None:
    on.pair(on.family.husband, HUSBAND)
    asked = on.fake.slash(HUSBAND, "familygroup", channel=HOME_CHANNEL)
    assert await on.pressed(asked) == [GROUP_ADMIN_ONLY_TEXT]
    on.fake.fail("POST", f"/{HOME_CHANNEL}/messages", 403, 50013)
    asked = on.fake.slash(ERIN, "familygroup", channel=HOME_CHANNEL)
    assert await on.pressed(asked) == [GROUP_CANT_WRITE_TEXT]
    assert on.channel.family_group.get() is None


async def test_talk_that_isnt_for_themi_is_never_handled_or_logged(
    on: Setup, erin: Member, caplog: pytest.LogCaptureFixture
) -> None:
    await link(on)
    caplog.set_level(logging.DEBUG)
    logged = on.family.db.scalar("SELECT COUNT(*) FROM message_log")
    said = on.fake.said_in(HOME_CHANNEL, ERIN, "x") | {"content": "between us"}
    await on.said(said)
    await on.said(on.fake.said_in(HOME_CHANNEL, STRANGER, "between us", mentions=True))
    await on.said(on.fake.said_in(SECRET_CHANNEL, ERIN, "between us", mentions=True))
    assert on.heard.events == [] and "between us" not in caplog.text
    assert on.family.db.scalar("SELECT COUNT(*) FROM message_log") == logged


async def test_a_mention_and_a_command_are_answered_in_the_group(on: Setup, erin: Member) -> None:
    await link(on)
    await on.said(on.fake.said_in(HOME_CHANNEL, ERIN, ", what's on today?", mentions=True))
    assert await on.pressed(on.fake.slash(ERIN, "today", channel=HOME_CHANNEL)) == []
    mention, command = on.heard.events
    assert (mention.text, mention.in_group) == ("what's on today?", True)
    assert (command.text, command.in_group) == ("/today", True)
    elsewhere = on.fake.slash(ERIN, "today", channel=SECRET_CHANNEL)
    assert await on.pressed(elsewhere) == [NOT_HERE_TEXT]
    # and what goes there, with a button for anyone
    husband = on.pair(on.family.husband, HUSBAND)
    await on.channel.send_text(
        erin, "Feeders?", [Button("Half", "alignment")], chat_id=int(HOME_CHANNEL), anyone=True
    )
    message, value = on.fake.button("", "Half", channel=HOME_CHANNEL)
    await on.pressed(on.fake.tap(HUSBAND, value, message, channel=HOME_CHANNEL))
    tapped = on.heard.events[-1]
    assert (tapped.member.id, tapped.in_group, tapped.kind) == (husband.id, True, "button")


async def test_taking_over_from_a_telegram_group_is_asked_first(on: Setup, erin: Member) -> None:
    on.pair(on.family.husband, HUSBAND)
    groups = on.channel.family_group
    groups.link(-5001, "Family", erin)
    asked = on.fake.slash(ERIN, "familygroup", channel=HOME_CHANNEL)
    (question,) = await on.pressed(asked)
    assert "(Family)" in question and groups.chat_id() == -5001
    row = on.fake.answers(asked)[-1].body["components"][0]["components"]
    yes, no = [b["custom_id"] for b in row]

    async def tap(user: str, answer: str) -> list[str]:
        return await on.pressed(on.fake.tap(user, answer, "1", channel=HOME_CHANNEL))

    await tap(ERIN, no)
    assert groups.chat_id() == -5001
    assert await tap(HUSBAND, yes) == [GROUP_ADMIN_ONLY_TEXT] and groups.chat_id() == -5001
    await tap(ERIN, yes)
    assert groups.is_family(int(HOME_CHANNEL), NAME)


async def test_the_groups_channel_being_deleted_unlinks_it(on: Setup, erin: Member) -> None:
    await link(on)
    await on.channel.dispatch("CHANNEL_DELETE", {"id": SECRET_CHANNEL})
    assert on.channel.family_group.get() is not None
    await on.channel.dispatch("CHANNEL_DELETE", {"id": HOME_CHANNEL})
    assert on.channel.family_group.get() is None


async def test_a_mention_missed_in_the_group_is_answered_later(on: Setup, erin: Member) -> None:
    await link(on)
    on.fake.said_in(HOME_CHANNEL, ERIN, "not for Themi")
    missed = on.fake.said_in(HOME_CHANNEL, ERIN, "are you there?", mentions=True)
    on.fake.state.messages[HOME_CHANNEL][-1] = {k: v for k, v in missed.items() if k != "guild_id"}
    async with on.running():
        await until(lambda: on.heard.events)
    (event,) = on.heard.events
    assert event.in_group and event.text == "are you there?"
