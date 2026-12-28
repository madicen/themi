"""SN6: she asks whether Santa's real, and her guardians choose what Themi goes by."""

from __future__ import annotations

import html
import logging
from collections.abc import AsyncIterator
from datetime import date, timedelta

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily, adults
from tests.fixtures.santa import eve, go, with_santa
from tests.fixtures.web import flash, sign_in, web_client
from tests.integration.test_wall_screen import frame
from tests.scenarios.harness import Scenario
from tests.scenarios.test_santa_side import job, refused, sheet
from themi import clock
from themi.accounts import Child
from themi.core.tools import ToolContext, ToolFailed
from themi_home import keys
from themi_home.santa import OTHER_DAYS
from themi_home.santa_children import SantaChildren, santa_child

ANSWER = "Good question, and one for Erin or Husband. I'll let them know you asked."
PAGE = "/children/christmas"


@pytest.fixture
async def s(family: SeededFamily, fake_telegram: FakeTelegram) -> AsyncIterator[Scenario]:
    async with with_santa(family, fake_telegram) as scenario:
        go(eve(16, 12, day=12))
        yield scenario


def allie_here(s: Scenario, pronouns: str = "she") -> Child:
    erin, store = s.member("Erin"), s.app.store
    allie = store.create_child(
        erin,
        "Alex",
        date(2019, 8, 14),
        nickname="Allie",
        pronouns=pronouns,
        guardians=adults(store),
    )
    children = s.app.services.get(keys.children)
    children.turn_on(erin, allie.id, "school")
    children.give(erin, allie.id, "wall_column")
    return store.get_child(allie.id)


def chosen(s: Scenario) -> SantaChildren:
    return s.app.services.get(SantaChildren)


async def ask(s: Scenario, child: Child, said: str) -> str:
    """At the wall, as she'd say it; what Themi answered."""
    async with web_client(s) as client:
        await frame(s, client)
        page = (await client.get("/wall")).text
        csrf = page.split('"X-CSRF-Token": "')[1].split('"')[0]
        got = await client.post(
            "/wall/talk", data={"csrf": csrf, "member": str(child.id), "text": said}
        )
        assert got.status_code == 200
    talk = s.app.services.get(keys.school_jobs).talk
    answer = talk.lines(child.id)[-1].text
    assert answer in html.unescape(got.text)
    return answer


def told(s: Scenario, name: str) -> list[str]:
    return [t for t in s.inbox(name) if "neither yes nor no" in t]


async def test_she_asks_and_a_guardian_says_shes_in_on_it(
    s: Scenario, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    allie = allie_here(s)
    assert await ask(s, allie, "Is Santa real?") == ANSWER
    assert told(s, "Erin") == [
        "Allie asked me something at the wall, and I left it for you and Husband.\n"
        "4:12 pm: “Is Santa real?”\n"
        f"I said: “{ANSWER}”\n"
        "I told her neither yes nor no. What should I go by when she asks about him?"
    ]
    assert len(told(s, "Husband")) == 1
    assert s.last_buttons("Erin") == ["He's coming", "She's in on it", "Not for us"]
    assert sheet(s, "Erin") == []  # not on the wall
    assert "real" not in caplog.text.casefold()

    [said] = await s.tap("Erin", "She's in on it")
    assert said == (
        "Allie's in on it. You can put her name on one of Santa's jobs. I won't message her, "
        "and the wall answers her as before."
    )
    assert await job(s, "Husband", "Allie has Santa's cookie", "add", "The cookie", "Allie") == (
        "On Santa's side: the cookie. Allie has it."
    )
    assert await ask(s, allie, "where's santa?") == OTHER_DAYS
    assert await ask(s, allie, "is santa just mom and dad?") == ANSWER


async def test_once_a_week_at_most(s: Scenario) -> None:
    allie = allie_here(s, pronouns="they")
    await ask(s, allie, "Is Santa real?")
    assert (
        "I told them neither yes nor no. What should I go by when they ask" in (told(s, "Erin")[0])
    )
    assert s.last_buttons("Erin")[1] == "They're in on it"
    go(eve(16, 11, day=19))
    assert await ask(s, allie, "Is Santa REALLY real?") == ANSWER
    assert len(told(s, "Erin")) == 1
    go(eve(16, 13, day=19))
    await ask(s, allie, "Does Santa exist?")
    assert len(told(s, "Erin")) == 2


async def test_nothing_of_it_is_kept(s: Scenario) -> None:
    allie = allie_here(s)
    await ask(s, allie, "Is Santa made up?")
    db = s.app.store.db
    holding = set()
    for row in db.query("SELECT name FROM sqlite_master WHERE type = 'table'"):
        if any("Santa made up" in str(dict(r)) for r in db.query(f'SELECT * FROM "{row["name"]}"')):
            holding.add(row["name"])
    assert holding <= {"outbox", "message_log"}  # the one message to her guardians
    logged = db.query("SELECT direction, member_id FROM message_log WHERE text LIKE '%made up%'")
    assert {r["direction"] for r in logged} == {"out"}
    assert allie.id not in {r["member_id"] for r in logged}


async def test_not_for_us(s: Scenario) -> None:
    allie = allie_here(s)
    chosen(s).change(s.member("Erin"), allie.id, "not_ours")
    go(eve(18))
    assert "Santa" not in await ask(s, allie, "where's santa?")
    assert await ask(s, allie, "is santa real?") == ANSWER


async def test_on_christmas_eve_she_hears_where_he_is(s: Scenario) -> None:
    allie = allie_here(s)
    go(eve(18, 5))
    assert (await ask(s, allie, "Where's Santa?")).startswith("Santa's in Nuuk.")


async def test_a_guardian_chooses_in_chat_or_on_the_page(s: Scenario) -> None:
    allie = allie_here(s)
    s.primary.queue_tool_call("santa_child", {"child": "Allie", "choice": "in"})
    [said] = await s.say("Erin", "Allie knows about Santa now")
    assert said.startswith("Allie's in on it.")
    assert chosen(s).choice(allie.id) == "in"
    async with web_client(s) as client:
        csrf = await sign_in(s, client, "Husband")
        page = (await client.get(PAGE)).text
        assert "Allie" in page and "She&#39;s in on it" in page
        await client.post(PAGE, data={"csrf": csrf, "child": str(allie.id), "choice": "coming"})
        assert "He's coming, for Allie." in html.unescape(await flash(client, PAGE))
        assert PAGE in (await client.get("/children")).text
    assert chosen(s).choice(allie.id) == "coming"


async def test_only_her_guardians(s: Scenario) -> None:
    allie, erin = allie_here(s), s.member("Erin")
    husband = s.member("Husband")
    clock.advance(timedelta(days=2))  # past the first day, when an added guardian is undone
    asked = s.app.store.ask_child_change(erin, allie.id, "remove_guardian", husband.id)
    assert asked is not None
    s.app.store.say_yes(husband, asked.id)
    with pytest.raises(ToolFailed):
        await santa_child.handler(
            ToolContext(s.member("Husband"), s.app.services, "Allie's in on it"),
            {"child": "Allie", "choice": "in"},
        )
    chosen(s).change(s.member("Erin"), allie.id, "in")
    said = await refused(s, "June has the cookie", "santa_job", action="add",
                         what="The cookie", who="June")  # fmt: skip
    assert s.app.services.get(keys.santa).side.jobs() == [] and said
    assert chosen(s).in_on_it("Allie", s.member("Husband")) is None
    assert await ask(s, allie, "is santa real?") == (
        "Good question, and one for Erin. I'll let them know you asked."
    )
    assert told(s, "Husband") == []


async def test_what_the_registry_says(s: Scenario) -> None:
    allie = allie_here(s)
    children = s.app.services.get(keys.children)

    def kinds() -> list[str]:
        return [words for module, words in children.kept_about(allie) if module == "santa"]

    assert kinds() == []
    chosen(s).change(s.member("Erin"), allie.id, "in")
    assert kinds() == ["how your family does Christmas"]
    clock.freeze(eve(12, day=1).replace(year=2032))  # she's 13
    assert kinds() == ["how your family does Christmas: you're in on it"]
