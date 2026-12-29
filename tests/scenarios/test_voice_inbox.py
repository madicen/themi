"""IN18: what someone adds to Todoist's Inbox or Microsoft To Do's Tasks, taken as something they
asked Themi for. Google Tasks has its own scenarios (`test_google_tasks.py`). The clock starts on
Wednesday 21 October 2026, 09:00 (Los Angeles)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import date

import httpx
import pytest

from tests.fakes.microsoft import FakeMicrosoft
from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.todoist import WORK, FakeTodoist
from tests.fakes.wiring import family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import sign_in, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_accounts_page import account_id, text
from tests.scenarios.test_outlook import ADDRESS as OUTLOOK
from tests.scenarios.test_outlook import add as add_outlook
from themi.modules import Module
from themi.standard.todoist import TodoistModule
from themi_microsoft.modules import MicrosoftModule, MicrosoftToDoModule
from themi_microsoft.sign_in import USES

ERIN = "erin@todoist.example"


@pytest.fixture
async def home(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_microsoft: FakeMicrosoft,
    fake_todoist: FakeTodoist,
) -> AsyncIterator[Scenario]:  # fmt: skip
    ours: list[Module] = [
        TodoistModule(fake_todoist.client()),
        MicrosoftModule(fake_microsoft.config(), date(2027, 1, 1)), MicrosoftToDoModule(),
    ]  # fmt: skip
    names = {m.name for m in ours}
    there = [m for m in family_modules() if m.name not in names]
    scenario = Scenario(family, fake_telegram, modules=[*there, *ours])
    await scenario.start()
    yield scenario
    await scenario.stop()


@pytest.fixture
async def web(home: Scenario) -> AsyncIterator[httpx.AsyncClient]:
    async with web_client(home) as client:
        yield client


async def todoist(home: Scenario, web: httpx.AsyncClient, fake: FakeTodoist, csrf: str) -> int:
    form = {"csrf": csrf, "password": f" {fake.token(ERIN)} "}
    assert (await web.post("/accounts/add/todoist", data=form)).status_code == 303
    aid = account_id(home, ERIN)
    await web.post(f"/accounts/{aid}/uses", data={"csrf": csrf, "tasks": "on"})
    return aid


async def to_do(home: Scenario, web: httpx.AsyncClient, fake: FakeMicrosoft, csrf: str) -> int:
    await add_outlook(web, fake, csrf)
    aid = account_id(home, OUTLOOK)
    await web.post(f"/accounts/{aid}/uses", data={"csrf": csrf, "tasks": "on"})
    return aid


async def run(home: Scenario, name: str = "todoist") -> object:
    handled = await home.run_periodic(f"{name}.inbox")
    await home.app.outbox.flush()
    return handled


def heard(home: Scenario) -> str:
    return home.primary.requests[-1].messages[-1].text


async def test_adding_todoist_asks_only_for_its_token(
    home: Scenario, web: httpx.AsyncClient, fake_todoist: FakeTodoist
) -> None:
    csrf = await sign_in(home, web, "Erin")
    assert "Tasks you add by voice" in (await web.get("/accounts/add")).text
    page = (await web.get("/accounts/add/todoist")).text
    assert "API token" in page and "Email address" not in page and "app password" not in page
    wrong = await web.post("/accounts/add/todoist", data={"csrf": csrf, "password": "nope"})
    assert wrong.status_code == 400 and "didn't accept that" in text(wrong.text)
    empty = await web.post("/accounts/add/todoist", data={"csrf": csrf, "password": " "})
    assert empty.status_code == 400 and "It needs the API token" in text(empty.text)
    fake_todoist.down = True
    form = {"csrf": csrf, "password": fake_todoist.token(ERIN)}
    down = await web.post("/accounts/add/todoist", data=form)
    assert down.status_code == 400 and "nothing was saved" in text(down.text)
    fake_todoist.down = False
    added = await web.post("/accounts/add/todoist", data=form)
    aid = account_id(home, ERIN)  # Todoist says whose it is
    assert added.headers["location"] == f"/accounts/{aid}/uses?new=1"
    page = (await web.get(added.headers["location"])).text
    assert 'name="tasks" checked' in page and "your Todoist Inbox" in text(page)
    fake_todoist.add(ERIN, "Milk")
    assert await run(home) == 0  # not until they've said
    await web.post(f"/accounts/{aid}/uses", data={"csrf": csrf, "tasks": "on"})
    page = text((await web.get("/accounts")).text)
    assert "Mail, calendars and tasks" in page and "Takes in what you add" in page


async def test_a_task_in_todoist_is_handled_and_ticked_off(
    home: Scenario, web: httpx.AsyncClient, fake_todoist: FakeTodoist
) -> None:
    fake_todoist.add(ERIN, "Learn the cello")
    await todoist(home, web, fake_todoist, await sign_in(home, web, "Erin"))
    assert await run(home) == 0  # there already: it stays
    fake_todoist.add(ERIN, "The quarterly report", project=WORK)
    fake_todoist.add(ERIN, "Water the plants", due={"date": "2026-10-22", "is_recurring": True})
    party = fake_todoist.add(ERIN, "Party", description="Saturday's", due={"date": "2026-10-24"})
    fake_todoist.add(ERIN, "balloons", parent_id=party)
    await home.advance(minutes=1)
    due = {"date": "2026-10-23T22:00:00Z", "is_recurring": False}
    fake_todoist.add(ERIN, "Call the plumber", due=due)
    home.primary.queue_text("A party.").queue_text("I'll remind you on Friday.")
    assert await run(home) == 2
    first, second = (r.messages[-1].text for r in home.primary.requests[-2:])
    assert (
        'Erin asked to add "Party" to Todoist, due Saturday 24 October, with the note '
        '"Saturday\'s; under it: balloons". Take it as something they asked for.' in first
    )
    assert '"Call the plumber" to Todoist, due Friday 23 October at 3 pm.' in second
    assert home.inbox("Erin")[-2:] == ["A party.", "I'll remind you on Friday."]
    assert fake_todoist.titles(ERIN) == ["Learn the cello", "Water the plants"]
    assert fake_todoist.titles(ERIN, WORK) == ["The quarterly report"]
    assert await run(home) == 0


async def test_an_item_is_handled_once_though_ticking_it_off_failed(
    home: Scenario, web: httpx.AsyncClient, fake_todoist: FakeTodoist
) -> None:
    await todoist(home, web, fake_todoist, await sign_in(home, web, "Erin"))
    await run(home)
    fake_todoist.add(ERIN, "Milk")
    fake_todoist.fail_closing = 2
    home.primary.queue_text("Noted milk.")
    assert await run(home) == 1
    assert await run(home) == 0 and fake_todoist.titles(ERIN) == ["Milk"]
    assert await run(home) == 0 and fake_todoist.titles(ERIN) == []
    assert home.inbox("Erin").count("Noted milk.") == 1


async def test_what_was_added_while_it_was_off_stays_theirs(
    home: Scenario, web: httpx.AsyncClient, fake_todoist: FakeTodoist
) -> None:
    csrf = await sign_in(home, web, "Erin")
    aid = await todoist(home, web, fake_todoist, csrf)
    await run(home)
    await web.post(f"/accounts/{aid}/uses", data={"csrf": csrf})
    fake_todoist.add(ERIN, "A present for Themi's birthday")
    assert await run(home) == 0
    await web.post(f"/accounts/{aid}/uses", data={"csrf": csrf, "tasks": "on"})
    assert await run(home) == 0 and len(fake_todoist.titles(ERIN)) == 1
    fake_todoist.add(ERIN, "Milk")
    home.primary.queue_text("Noted milk.")
    assert await run(home) == 1 and len(fake_todoist.titles(ERIN)) == 1


async def test_a_token_thats_refused_is_said_once_and_a_new_one_mends_it(
    home: Scenario, web: httpx.AsyncClient, fake_todoist: FakeTodoist
) -> None:
    csrf = await sign_in(home, web, "Erin")
    aid = await todoist(home, web, fake_todoist, csrf)
    await run(home)
    fake_todoist.down = True
    await run(home)
    await home.advance(hours=2)
    assert "Not answering" in (await web.get("/accounts")).text
    fake_todoist.down = False
    fake_todoist.refusing.add(ERIN)
    await run(home)
    await run(home)
    told = [t for t in home.inbox("Erin") if "Todoist stopped accepting its API token" in t]
    assert len(told) == 1
    page = text((await web.get("/accounts")).text)
    assert "Needs a new token" in page and "Enter a new token" in page
    fake_todoist.refusing.clear()
    fake_todoist.add(ERIN, "Milk")  # while Themi couldn't look
    other = {"csrf": csrf, "password": fake_todoist.token("sam@todoist.example")}
    answer = await web.post(f"/accounts/{aid}/password", data=other)
    assert "That one is for sam@todoist.example" in text(answer.text)
    form = {"csrf": csrf, "password": fake_todoist.token(ERIN)}
    await web.post(f"/accounts/{aid}/password", data=form)
    home.primary.queue_text("Noted milk.")
    assert await run(home) == 1


async def test_to_do_beside_todoist_for_one_person(
    home: Scenario, web: httpx.AsyncClient, fake_todoist: FakeTodoist, fake_microsoft: FakeMicrosoft
) -> None:
    csrf = await sign_in(home, web, "Erin")
    await todoist(home, web, fake_todoist, csrf)
    fake_microsoft.add_account(OUTLOOK)
    theirs = fake_microsoft.state.todo[OUTLOOK]
    for n in range(3):
        theirs.add(f"Old one {n}")
    aid = await to_do(home, web, fake_microsoft, csrf)
    assert await run(home) == 0 and await run(home, "microsoft_todo") == 0
    fake_todoist.add(ERIN, "Milk")
    theirs.add("Bread", to="AQmade=")
    theirs.add("Bins", recurrence={"pattern": {"type": "weekly"}})
    theirs.add(
        "Dentist", body={"content": "<p>the <b>new</b> one</p>", "contentType": "html"},
        dueDateTime={"dateTime": "2026-10-23T07:00:00.0000000", "timeZone": "UTC"},
    )  # fmt: skip
    theirs.fail_completing = 1
    home.primary.queue_text("Noted milk.").queue_text("Noted the dentist.")
    assert await run(home) == 1 and "to Todoist" in heard(home)
    assert await run(home, "microsoft_todo") == 1
    assert (
        '"Dentist" to Microsoft To Do, due Friday 23 October, with the note "the new '
        'one"' in heard(home)
    )
    assert "Dentist" in theirs.titles()  # marking it failed
    assert await run(home, "microsoft_todo") == 0
    assert theirs.titles(status="completed") == ["Dentist"]
    assert theirs.titles("AQmade=") == ["Bread"]
    assert theirs.titles() == ["Old one 0", "Old one 1", "Old one 2", "Bins"]
    await web.post(f"/accounts/{aid}/uses", data={"csrf": csrf})
    theirs.add("Eggs")
    assert await run(home, "microsoft_todo") == 0


async def test_an_outlook_account_asks_first_and_todo_starts_unticked(
    home: Scenario, web: httpx.AsyncClient, fake_microsoft: FakeMicrosoft
) -> None:
    csrf = await sign_in(home, web, "Erin")
    there = await web.post("/accounts/microsoft/sign-in", data={"csrf": csrf})
    assert USES["tasks"] in there.headers["location"]
    await web.get(fake_microsoft.consent(there.headers["location"], OUTLOOK))
    aid = account_id(home, OUTLOOK)
    page = (await web.get(f"/accounts/{aid}/uses?new=1")).text
    assert "Tasks list in Microsoft To Do" in text(page)
    await web.post(f"/accounts/{aid}/uses", data={"csrf": csrf, "tasks": "on"})
    fake_microsoft.take_back(OUTLOOK)
    await home.advance(hours=2)
    await run(home, "microsoft_todo")
    assert "Needs signing in" in (await web.get("/accounts")).text
