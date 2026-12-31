"""NY7: she asks at the wall when the ball drops, and whether it's really midnight."""

from __future__ import annotations

import logging
from datetime import timedelta

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily
from tests.fixtures.new_year import PACIFIC, chosen, eve, go, new_year, with_new_year
from tests.scenarios.harness import Scenario
from tests.scenarios.test_santa_children import allie_here, ask
from themi import clock
from themi_home import wall_talk

REALLY = "Is it really midnight?"
LEFT = "Good question, and one for Erin or Husband. I'll let them know you asked."
OURS = "This one's our own midnight. The one on the clock comes later tonight."


def told(s: Scenario, name: str) -> list[str]:
    return [t for t in s.inbox(name) if "neither yes nor no" in t]


async def test_an_evening_with_a_city(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with with_new_year(family, fake_telegram) as s:
        allie = allie_here(s)
        go(eve(18, 18))
        assert await ask(s, allie, "When does the ball drop?") == "In 42 minutes."
        assert await ask(s, allie, REALLY) == (
            "Not yet. The ball lands at midnight in Rio de Janeiro. Ours comes later tonight."
        )
        assert await ask(s, allie, "what time is it?") == "It's 6:18 pm."  # never a lie
        go(eve(19, 0, 20))
        assert await ask(s, allie, REALLY) == (
            "It's midnight in Rio de Janeiro. Ours comes later tonight."
        )
        assert await ask(s, allie, "when does the ball drop") == (
            "It's just come down. Happy New Year!"
        )
        go(eve(19, 30))
        assert await ask(s, allie, "Is it new year yet?") == (
            "It was midnight in Rio de Janeiro when the ball came down. Ours comes later tonight."
        )
        # nothing says there's another to come
        assert await ask(s, allie, "when does the ball drop?") == (
            "It's come down already. Happy New Year!"
        )
        go(eve(0, 10, day=1))
        assert await ask(s, allie, REALLY) == "It's 2027 here now."
        go(eve(9, 0, day=1))
        assert await ask(s, allie, "Was it really midnight?") == (
            "It was midnight in Rio de Janeiro when the ball came down. Ours came later."
        )
        assert told(s, "Erin") == []
        go(eve(9, 0, day=1) + timedelta(days=1))
        assert await ask(s, allie, REALLY) == "You can ask me what needs doing."


async def test_with_no_city_and_while_it_waits(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_new_year(
        family, fake_telegram, drops_at="19:15", wait_for_word=True, hide_clock=False
    ) as s:
        allie = allie_here(s)
        go(eve(18, 50))
        assert await ask(s, allie, REALLY) == f"Not yet. {OURS}"
        assert "pm" not in await ask(s, allie, "what time is it?")  # the clock's there to read
        go(eve(19, 16))
        assert await ask(s, allie, "when does the ball drop?") == (
            "It's waiting at the top for a grown-up to send it down."
        )
        new_year(s).side.change("send_down", s.member("Erin"))
        clock.advance(timedelta(seconds=70))
        assert await ask(s, allie, REALLY) == OURS


async def test_with_no_drop_of_theirs(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with with_new_year(family, fake_telegram, early_drop=False, asked_really="ask") as s:
        allie = allie_here(s)
        go(eve(18))
        assert await ask(s, allie, REALLY) == "Not yet. Midnight comes later tonight."
        assert await ask(s, allie, "when does the ball drop?") == "In 6 hours."
        assert told(s, "Erin") == []


async def test_left_for_a_grown_up_who_hears_once(
    family: SeededFamily, fake_telegram: FakeTelegram, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    async with with_new_year(family, fake_telegram, asked_really="ask") as s:
        allie = allie_here(s)
        go(eve(19, 0, 20))
        assert await ask(s, allie, "Is it REALLY midnight?") == LEFT
        assert told(s, "Erin") == [
            "Allie asked me something at the wall, and I left it for you and Husband.\n"
            f"7 pm: \u201cIs it REALLY midnight?\u201d\nI said: \u201c{LEFT}\u201d\n"
            "I told her neither yes nor no."
        ]
        clock.advance(timedelta(minutes=10))
        assert await ask(s, allie, "It's not really midnight") == LEFT
        assert (len(told(s, "Erin")), len(told(s, "Husband"))) == (1, 1)
        assert "really midnight" not in caplog.text.casefold()

        db, holding = s.app.store.db, set()
        for row in db.query("SELECT name FROM sqlite_master WHERE type = 'table'"):
            name = row["name"]
            if any("REALLY" in str(dict(r)) for r in db.query(f'SELECT * FROM "{name}"')):
                holding.add(name)
        assert holding <= {"outbox", "message_log"}  # the one message to her guardians
        # and the wall's talk sheet leaves that out
        lines = wall_talk.lines(s.app.services, s.member("Erin"), PACIFIC)
        assert "midnight" not in str(lines)


async def test_one_guardian(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with with_new_year(family, fake_telegram, asked_really="ask") as s:
        allie = allie_here(s, pronouns="they")
        store, husband = s.app.store, s.member("Husband")
        store.db.execute(
            "DELETE FROM member_guardians WHERE child_id = ? AND adult_id = ?",
            (allie.id, husband.id),
        )
        go(eve(18))
        assert await ask(s, allie, REALLY) == (
            "Good question, and one for Erin. I'll let them know you asked."
        )
        [said] = told(s, "Erin")
        assert "I left it for you.\n" in said and "I told them neither" in said
        assert told(s, "Husband") == []


async def test_the_setting_is_the_households(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_new_year(family, fake_telegram) as s:
        assert new_year(s).settings().asked_really == "whose"
        chosen(s, asked_really="ask")
        assert new_year(s).settings().asked_really == "ask"
