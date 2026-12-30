"""AP5: My Themi on the wall: someone's own website on the frame, once they say so on their
phone, until they press Done or walk away."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from datetime import timedelta

import httpx
import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.surfaces import website
from tests.fixtures.web import csrf_of, sign_in, web_client
from tests.integration.test_wall_page import devices, paired
from tests.scenarios.harness import Scenario
from themi import clock
from themi.localtime import to_utc_iso
from themi.standard.web_chat import WebChatModule
from themi.web.auth import COOKIE_NAME
from themi_home.wall import WallModule
from themi_home.wall_view import WallSettings
from themi_home.wall_visits import TOO_OFTEN


@pytest.fixture
async def home(family: SeededFamily, fake_telegram: FakeTelegram) -> AsyncIterator[Scenario]:
    modules = [*family_modules(), WebChatModule(), WallModule()]
    scenario = Scenario(family, fake_telegram, modules=modules)
    await scenario.start()
    try:
        yield scenario
    finally:
        await scenario.stop()


async def press(s: Scenario, frame: httpx.AsyncClient, who: str | int) -> httpx.Response:
    """Their name, under My Themi on the wall."""
    page = (await frame.get("/wall")).text
    token = re.search(r'X-CSRF-Token": "([^"]+)"', page)
    assert token is not None
    member_id = who if isinstance(who, int) else s.member(who).id
    return await frame.post(
        "/wall/mine", data={"member": str(member_id)}, headers={"X-CSRF-Token": token[1]}
    )


def poll_of(sheet: httpx.Response) -> str:
    found = re.search(r'hx-get="(/wall/mine/\d+)"', sheet.text)
    assert found is not None, sheet.text
    return found[1]


def number_on(sheet: httpx.Response) -> str:
    found = re.search(r'class="mine-number"[^>]*>(\d\d)<', sheet.text)
    assert found is not None, sheet.text
    return found[1]


def asked(s: Scenario, name: str) -> list[str]:
    return [text for text in s.inbox(name) if "on the Hall? It shows" in text]


async def opened(s: Scenario, frame: httpx.AsyncClient, name: str = "Erin") -> None:
    sheet = await press(s, frame, name)
    await s.tap(name, "Open it")
    answer = await frame.get(poll_of(sheet))
    assert answer.headers["HX-Redirect"] == "/"


async def test_erin_opens_hers_ticks_something_and_walks_away(home: Scenario) -> None:
    erin = home.member("Erin")
    task = home.app.db.execute(
        "INSERT INTO tasks (title, kind, effort, created_by, default_owner, assignee, "
        "assign_reason, created_at) VALUES ('Water the ferns', 'physical', 1, ?, ?, ?, '', ?)",
        (erin.id, erin.id, erin.id, to_utc_iso(clock.now())),
    )
    async with web_client(home) as frame:
        await paired(home, frame)
        top = (await frame.get("/wall")).text
        assert 'hx-get="/wall/mine"' in top
        assert "Erin" in (await frame.get("/wall/mine")).text

        sheet = await press(home, frame, "Erin")
        assert "Check your phone" in sheet.text
        [message] = asked(home, "Erin")
        assert message.endswith(
            f"Open your Themi on the Hall? It shows {number_on(sheet)}. "
            "Anyone in the room can see it."
        )
        assert home.last_buttons("Erin") == ["Open it", "Not me"]
        assert (await frame.get(poll_of(sheet))).status_code == 204  # still waiting

        await home.tap("Erin", "Open it")
        answer = await frame.get(poll_of(sheet))
        assert answer.headers["HX-Redirect"] == "/"
        page = (await frame.get("/")).text
        assert "Erin's Themi" in page and "Done" in page
        assert "is open on the Hall. It closes after 3 minutes" in home.edits("Erin")[-1]["text"]

        tasks = await frame.get("/tasks")
        assert "Water the ferns" in tasks.text
        done = await frame.post(f"/tasks/{task}/done", data={"csrf": csrf_of(tasks.text)})
        assert done.status_code in (200, 303)

        clock.advance(timedelta(minutes=3))
        for path in ("/", "/tasks", "/chat"):
            gone = await frame.get(path)
            assert gone.status_code == 303 and gone.headers["location"] == "/wall"
        wall = (await frame.get("/wall")).text
        assert "Erin's Themi" not in wall and 'hx-get="/wall/mine"' in wall
        # the ask worked once
        assert "HX-Redirect" not in (await frame.get(poll_of(sheet))).headers


async def test_not_me_closes_it_without_saying_why_and_stops_more(home: Scenario) -> None:
    async with web_client(home) as frame:
        await paired(home, frame)
        sheet = await press(home, frame, "Erin")
        await home.tap("Erin", "Not me")
        answer = await frame.get(poll_of(sheet))
        assert "That wasn&#39;t opened." in answer.text or "That wasn't opened." in answer.text
        assert "Not me" not in answer.text and COOKIE_NAME not in frame.cookies
        again = await press(home, frame, "Erin")
        assert TOO_OFTEN.split(".")[1].strip() in again.text
        assert len(asked(home, "Erin")) == 1
        # only for the person who said so, and for ten minutes
        assert "Check your phone" in (await press(home, frame, "Husband")).text
        clock.advance(timedelta(minutes=10))
        assert "Check your phone" in (await press(home, frame, "Erin")).text


async def test_someone_is_asked_three_times_in_ten_minutes_at_most(home: Scenario) -> None:
    async with web_client(home) as frame:
        await paired(home, frame)
        for _ in range(3):
            assert "Check your phone" in (await press(home, frame, "Erin")).text
        assert "Check your phone" not in (await press(home, frame, "Erin")).text
        assert len(asked(home, "Erin")) == 3


async def test_an_ask_runs_out_after_two_minutes(home: Scenario) -> None:
    async with web_client(home) as frame:
        await paired(home, frame)
        sheet = await press(home, frame, "Erin")
        clock.advance(timedelta(minutes=2))
        await home.tap("Erin", "Open it")
        assert "no longer waiting" in home.edits("Erin")[-1]["text"]
        assert "HX-Redirect" not in (await frame.get(poll_of(sheet))).headers


async def test_a_yes_the_frame_never_collected_runs_out_too(home: Scenario) -> None:
    async with web_client(home) as frame:
        await paired(home, frame)
        sheet = await press(home, frame, "Erin")
        await home.tap("Erin", "Open it")
        clock.advance(timedelta(minutes=2))
        assert "HX-Redirect" not in (await frame.get(poll_of(sheet))).headers


async def test_another_frame_cant_use_the_ask(home: Scenario) -> None:
    async with web_client(home) as frame, web_client(home) as other, web_client(home) as nobody:
        await paired(home, frame)
        await paired(home, other)
        sheet = await press(home, frame, "Erin")
        await home.tap("Erin", "Open it")
        assert "HX-Redirect" not in (await other.get(poll_of(sheet))).headers
        assert (await nobody.get(poll_of(sheet))).status_code == 401
        assert (await frame.get(poll_of(sheet))).headers["HX-Redirect"] == "/"


async def test_a_new_ask_on_the_frame_replaces_the_one_before(home: Scenario) -> None:
    async with web_client(home) as frame:
        await paired(home, frame)
        first = await press(home, frame, "Husband")
        await press(home, frame, "Erin")
        await home.tap("Husband", "Open it")
        assert "HX-Redirect" not in (await frame.get(poll_of(first))).headers


async def test_signing_the_frame_out_ends_the_visit_and_the_ask(home: Scenario) -> None:
    async with web_client(home) as frame, web_client(home) as phone:
        await paired(home, frame)
        await opened(home, frame)
        assert (await frame.get("/")).status_code == 200
        csrf = await sign_in(home, phone, "Erin")
        [device] = devices(home).all()
        await phone.post(f"/wall/frames/{device.id}/revoke", data={"csrf": csrf})
        assert (await frame.get("/")).status_code == 303


async def test_going_back_to_the_wall_ends_it(home: Scenario) -> None:
    """So nobody's website is one press of Back away from the wall."""
    async with web_client(home) as frame:
        await paired(home, frame)
        await opened(home, frame)
        await frame.get("/wall")
        assert (await frame.get("/")).status_code == 303


async def test_with_no_phone_it_waits_in_the_websites_chat(home: Scenario) -> None:
    husband = home.member("Husband")
    home.app.db.execute(
        "DELETE FROM member_identities WHERE member_id = ? AND channel = 'telegram'", (husband.id,)
    )
    async with web_client(home) as frame:
        await paired(home, frame)
        sheet = await press(home, frame, husband.id)
        assert "Check the website" in sheet.text
        chat = website(home).messages(home.app.store.get_member(husband.id))
        [message] = [m.text for m in chat if "It shows" in m.text]
        assert number_on(sheet) in message


async def test_the_ask_is_never_on_the_wall(home: Scenario) -> None:
    async with web_client(home) as frame:
        await paired(home, frame)
        await press(home, frame, "Erin")
        talk = await frame.get(f"/wall/talk?member={home.member('Erin').id}")
        assert "Open it" not in talk.text and "It shows" not in talk.text


async def test_the_time_and_the_button_are_settings(home: Scenario) -> None:
    store, erin = home.app.store, home.member("Erin")
    store.save_household(erin, WallSettings, visit_minutes=5)
    async with web_client(home) as frame:
        await paired(home, frame)
        await opened(home, frame)
        clock.advance(timedelta(minutes=4))
        assert (await frame.get("/")).status_code == 200
        clock.advance(timedelta(minutes=1))
        assert (await frame.get("/")).status_code == 303
        store.save_household(erin, WallSettings, my_themi=False)
        assert 'hx-get="/wall/mine"' not in (await frame.get("/wall")).text
        assert (await frame.get("/wall/mine")).status_code == 404


async def test_on_their_own_phone_the_wall_just_opens_the_website(home: Scenario) -> None:
    async with web_client(home) as phone:
        await sign_in(home, phone, "Erin")
        assert (await phone.get("/wall/mine")).headers["HX-Redirect"] == "/"
