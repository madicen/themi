"""IN19: the grocery list in a person's own Todoist and Microsoft To Do, beside OurGroceries and
Google Keep, none of them echoing another. The clock starts on Wednesday 21 October 2026, 09:00."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import date

import httpx
import pytest

from tests.fakes.keep import FakeKeep
from tests.fakes.microsoft import FakeMicrosoft
from tests.fakes.ourgroceries import FakeOurGroceries
from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.todoist import INBOX, FakeTodoist
from tests.fakes.wiring import connector_options, family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import sign_in, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_accounts_page import account_id, text
from tests.scenarios.test_keep import link as link_keep
from tests.scenarios.test_outlook import ADDRESS as OUTLOOK
from tests.scenarios.test_outlook import add as add_outlook
from themi.modules import Module
from themi.standard.todoist import TodoistModule
from themi_home import keys
from themi_home.groceries import GroceryList
from themi_microsoft.modules import MicrosoftModule, MicrosoftToDoModule

ERIN = "erin@todoist.example"
KEEP = "erin@keep.example"


@pytest.fixture
async def home(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_microsoft: FakeMicrosoft,
    fake_todoist: FakeTodoist, fake_ourgroceries: FakeOurGroceries, fake_keep: FakeKeep,
) -> AsyncIterator[Scenario]:  # fmt: skip
    ours: list[Module] = [
        TodoistModule(fake_todoist.client()),
        MicrosoftModule(fake_microsoft.config(), date(2027, 1, 1)), MicrosoftToDoModule(),
    ]  # fmt: skip
    names = {m.name for m in ours}
    there = family_modules(connector_options(ourgroceries=fake_ourgroceries, keep=fake_keep))
    scenario = Scenario(
        family, fake_telegram, modules=[*(m for m in there if m.name not in names), *ours]
    )
    await scenario.start()
    yield scenario
    await scenario.stop()


@pytest.fixture
async def web(home: Scenario) -> AsyncIterator[httpx.AsyncClient]:
    async with web_client(home) as client:
        yield client


def groceries(home: Scenario) -> GroceryList:
    return home.app.services.get(keys.groceries)


def needed(home: Scenario) -> list[str]:
    return [i.name for i in groceries(home).needed()]


def status(home: Scenario, name: str) -> str:
    row = home.app.db.one(
        "SELECT status FROM grocery_list WHERE name = ? ORDER BY id DESC LIMIT 1", (name,)
    )
    assert row is not None
    return str(row["status"])


async def sync(home: Scenario) -> object:
    return await home.run_periodic("groceries.apps")


async def switch(web: httpx.AsyncClient, aid: int, csrf: str, *uses: str) -> None:
    await web.post(f"/accounts/{aid}/uses", data={"csrf": csrf, **dict.fromkeys(uses, "on")})


async def todoist(home: Scenario, web: httpx.AsyncClient, fake: FakeTodoist, csrf: str) -> int:
    form = {"csrf": csrf, "password": fake.token(ERIN)}
    await web.post("/accounts/add/todoist", data=form)
    aid = account_id(home, ERIN)
    await switch(web, aid, csrf, "groceries")
    return aid


async def to_do(home: Scenario, web: httpx.AsyncClient, fake: FakeMicrosoft, csrf: str) -> int:
    await add_outlook(web, fake, csrf)
    aid = account_id(home, OUTLOOK)
    await switch(web, aid, csrf, "groceries")
    return aid


async def test_a_groceries_project_in_todoist_is_kept_in_step(
    home: Scenario, web: httpx.AsyncClient, fake_todoist: FakeTodoist
) -> None:
    csrf = await sign_in(home, web, "Erin")
    groceries(home).add(["eggs", "rice"], by=home.family.husband)
    fake_todoist.token(ERIN)
    mine = fake_todoist.project(ERIN, "groceries ")  # as she wrote it
    fake_todoist.add(ERIN, "Oat milk", project=mine)
    fake_todoist.add(ERIN, "Eggs", project=mine)
    aid = await todoist(home, web, fake_todoist, csrf)
    page = text((await web.get("/accounts")).text)
    assert "In step with your Groceries list" in page

    assert await sync(home) == 1
    assert needed(home) == ["eggs", "rice", "oat milk"]
    assert groceries(home).needed()[-1].added_by == home.family.erin.id
    assert fake_todoist.titles(ERIN, mine) == ["Oat milk", "Eggs", "rice"]
    assert fake_todoist.titles(ERIN, INBOX) == []

    fake_todoist.tick(ERIN, "Oat milk")  # bought there
    fake_todoist.delete(ERIN, "rice")  # and one she changed her mind about
    groceries(home).finish("eggs")  # bought here
    groceries(home).add(["jam"], by=home.family.husband)
    await sync(home)
    assert (status(home, "oat milk"), status(home, "rice")) == ("bought", "removed")
    pantry = home.app.db.one("SELECT status FROM pantry_items WHERE name = 'oat milk'")
    assert pantry is not None and pantry["status"] == "plenty"
    assert fake_todoist.titles(ERIN, mine) == ["jam"]

    fake_todoist.tick(ERIN, "Eggs", done=False)  # needed again, there
    groceries(home).finish("jam", "removed")
    assert await sync(home) == 1 and needed(home) == ["eggs"]
    assert fake_todoist.titles(ERIN, mine) == ["Eggs"]
    writes = list(fake_todoist.writes)
    assert await sync(home) == 0 and fake_todoist.writes == writes

    # Off, a while passes, and on again: the two lists are joined, and nothing's read as deleted
    await switch(web, aid, csrf)
    await sync(home)
    fake_todoist.delete(ERIN, "Eggs")
    await switch(web, aid, csrf, "groceries")
    await sync(home)
    assert needed(home) == ["eggs"] and fake_todoist.titles(ERIN, mine) == ["eggs"]


async def test_a_list_deleted_there_is_made_again_and_not_read_as_all_removed(
    home: Scenario, web: httpx.AsyncClient, fake_todoist: FakeTodoist
) -> None:
    groceries(home).add(["eggs", "rice"], by=home.family.husband)
    await todoist(home, web, fake_todoist, await sign_in(home, web, "Erin"))
    await sync(home)
    first = fake_todoist.project(ERIN, "Groceries")
    del fake_todoist.projects[ERIN][first]
    fake_todoist.tasks[ERIN].clear()
    await sync(home)
    assert needed(home) == ["eggs", "rice"]
    again = fake_todoist.project(ERIN, "Groceries")
    assert again != first and fake_todoist.titles(ERIN, again) == ["eggs", "rice"]


async def test_one_that_fails_waits_and_the_rest_go(
    home: Scenario, web: httpx.AsyncClient, fake_todoist: FakeTodoist
) -> None:
    groceries(home).add(["eggs", "rice"], by=home.family.husband)
    await todoist(home, web, fake_todoist, await sign_in(home, web, "Erin"))
    fake_todoist.fail_adding = 1
    await sync(home)
    there = fake_todoist.project(ERIN, "Groceries")
    assert fake_todoist.titles(ERIN, there) == ["rice"]
    await home.advance(minutes=2)
    await sync(home)
    assert fake_todoist.titles(ERIN, there) == ["rice", "eggs"]
    fake_todoist.down = True
    await sync(home)
    assert needed(home) == ["eggs", "rice"]


async def test_a_list_in_to_do(
    home: Scenario, web: httpx.AsyncClient, fake_microsoft: FakeMicrosoft
) -> None:
    csrf = await sign_in(home, web, "Erin")
    groceries(home).add(["eggs", "rice", "tea"], by=home.family.husband)
    await to_do(home, web, fake_microsoft, csrf)
    theirs = fake_microsoft.state.todo[OUTLOOK]
    await sync(home)
    there = theirs.list("Groceries")
    assert theirs.titles(there) == ["eggs", "rice", "tea"] and theirs.titles() == []
    theirs.named(there, "eggs")["status"] = "completed"
    del theirs.lists[there][theirs.named(there, "rice")["id"]]
    theirs.add("Leeks", to=there)
    groceries(home).finish("tea")
    assert await sync(home) == 1
    assert (status(home, "eggs"), status(home, "rice")) == ("bought", "removed")
    assert needed(home) == ["leeks"] and theirs.titles(there) == ["Leeks"]
    groceries(home).finish("leeks", "removed")
    await sync(home)
    assert theirs.titles(there) == [] and ("delete", "Leeks") in theirs.writes


async def test_four_apps_on_one_list_settle_without_an_echo(
    home: Scenario, web: httpx.AsyncClient, fake_todoist: FakeTodoist,
    fake_microsoft: FakeMicrosoft, fake_ourgroceries: FakeOurGroceries, fake_keep: FakeKeep,
) -> None:  # fmt: skip
    csrf = await sign_in(home, web, "Erin")
    await todoist(home, web, fake_todoist, csrf)
    await to_do(home, web, fake_microsoft, csrf)
    link_keep(home, fake_keep, home.family.erin, KEEP)
    theirs = fake_microsoft.state.todo[OUTLOOK]
    fake_keep.put(KEEP, "Milk")
    fake_ourgroceries.put("Bread")
    project = fake_todoist.project(ERIN, "Groceries")
    fake_todoist.add(ERIN, "MILK", project=project)
    theirs.add("Limes", to=theirs.list("Groceries"))

    async def everyone() -> None:
        await home.advance(minutes=2)
        for job in ("groceries.keep", "groceries.mirror", "groceries.apps"):
            await home.run_periodic(job)

    def lists() -> list[list[str]]:
        return [
            sorted(name.lower() for name in names)
            for names in (
                needed(home), fake_keep.unchecked_texts(KEEP), fake_ourgroceries.values(),
                fake_todoist.titles(ERIN, project), theirs.titles(theirs.list("Groceries")),
            )
        ]  # fmt: skip

    def writes() -> tuple[int, ...]:
        calls = fake_ourgroceries.calls
        return (
            calls["add"] + calls["cross"] + calls["remove"], fake_keep.calls["apply"],
            len(fake_todoist.writes), len(theirs.writes),
        )  # fmt: skip

    await everyone()
    await everyone()
    assert lists() == [["bread", "limes", "milk"]] * 5
    settled = writes()
    await everyone()
    assert writes() == settled

    fake_todoist.tick(ERIN, "MILK")  # bought in one: off all of them
    theirs.lists[theirs.list("Groceries")].popitem()  # deleted in another
    fake_ourgroceries.put("Salt")
    await everyone()
    await everyone()
    left = sorted(needed(home))
    assert "salt" in left and "milk" not in left and len(left) == 2
    assert lists() == [left] * 5
    settled = writes()
    await everyone()
    assert writes() == settled
