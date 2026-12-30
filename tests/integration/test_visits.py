"""AP4: a visit, a person's own website on a shared screen for a few minutes: how it ends, what
it doesn't open, and that the wall under it is still everyone's screen."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from datetime import timedelta

import httpx
import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import csrf_of, sign_in, visiting, web_client
from tests.integration.test_wall_page import paired, wall
from tests.scenarios.harness import Scenario
from tests.scenarios.test_golden import routes_of
from themi import clock
from themi.standard.web_chat import WebChatModule
from themi.web.auth import COOKIE_NAME, VISIT, WebAuth
from themi.web.visits import refused, refused_command
from themi_home.wall import WallModule

__all__ = ["wall"]  # the fixture


@pytest.fixture
async def chatting(family: SeededFamily, fake_telegram: FakeTelegram) -> AsyncIterator[Scenario]:
    """With the website's chat and the wall."""
    modules = [*family_modules(), WebChatModule(), WallModule()]
    scenario = Scenario(family, fake_telegram, modules=modules)
    await scenario.start()
    try:
        yield scenario
    finally:
        await scenario.stop()


OWN_PHONE = "Open this on your own phone"


async def open_there(client: httpx.AsyncClient, path: str = "/") -> bool:
    """Whether the page opens; if not, it must have led back to the wall."""
    response = await client.get(path)
    if response.status_code == 200:
        return True
    assert response.status_code == 303 and response.headers["location"] == "/wall"
    return False


async def test_it_ends_after_three_minutes_without_a_touch(scenario: Scenario) -> None:
    async with web_client(scenario) as frame:
        csrf = await visiting(scenario, frame, "Erin")
        page = (await frame.get("/")).text
        assert "Erin's Themi" in page and 'action="/visit/done"' in page
        clock.advance(timedelta(seconds=179))
        assert await open_there(frame)  # reading a page isn't a touch
        clock.advance(timedelta(seconds=1))
        assert not await open_there(frame)
        # too late: a touch doesn't bring it back
        assert (await frame.post("/visit/still", data={"csrf": csrf})).status_code == 303
        assert not await open_there(frame)


async def test_a_page_asking_by_itself_does_not_keep_it_open(chatting: Scenario) -> None:
    async with web_client(chatting) as frame:
        await visiting(chatting, frame, "Erin")
        await frame.get("/chat")
        for _ in range(17):
            clock.advance(timedelta(seconds=10))
            assert (await frame.get("/chat/log")).status_code == 200
        clock.advance(timedelta(seconds=10))
        late = await frame.get("/chat/log", headers={"HX-Request": "true"})
        assert late.status_code == 401 and late.headers["HX-Redirect"] == "/wall"


async def test_a_touch_keeps_it_going_for_an_hour_at_most(scenario: Scenario) -> None:
    async with web_client(scenario) as frame:
        csrf = await visiting(scenario, frame, "Erin")
        for _ in range(29):
            clock.advance(timedelta(minutes=2))
            assert (await frame.post("/visit/still", data={"csrf": csrf})).status_code == 204
        clock.advance(timedelta(seconds=119))
        assert await open_there(frame)
        clock.advance(timedelta(seconds=1))
        assert not await open_there(frame)


async def test_a_touch_needs_the_pages_own_token(scenario: Scenario) -> None:
    async with web_client(scenario) as frame:
        await visiting(scenario, frame, "Erin")
        assert (await frame.post("/visit/still", data={"csrf": "made up"})).status_code == 403


async def test_done_ends_it_at_once(scenario: Scenario) -> None:
    async with web_client(scenario) as frame:
        csrf = await visiting(scenario, frame, "Erin")
        done = await frame.post("/visit/done", data={"csrf": csrf})
        assert done.status_code == 303 and done.headers["location"] == "/wall"
        assert not await open_there(frame)


async def test_ending_a_screens_visits_leaves_other_screens_and_sessions(
    scenario: Scenario,
) -> None:
    async with (
        web_client(scenario) as frame,
        web_client(scenario) as other,
        web_client(scenario) as phone,
    ):
        await visiting(scenario, frame, "Erin")
        await visiting(scenario, other, "Erin", key="wall:2")
        await sign_in(scenario, phone, "Erin")
        WebAuth(scenario.app.store).end_visits("wall:1")
        assert not await open_there(frame)
        assert await open_there(other) and await open_there(phone)
        # and one screen has one visit
        await visiting(scenario, frame, "Husband", key="wall:2")
        assert not await open_there(other)


async def test_an_ordinary_session_is_as_it_was(scenario: Scenario) -> None:
    async with web_client(scenario) as phone:
        await sign_in(scenario, phone, "Erin")
        page = (await phone.get("/")).text
        assert 'id="visit"' not in page and "visit.js" not in page
        assert "Sign out" in page and 'href="/modules"' in page
        for _ in range(3):
            clock.advance(timedelta(days=29))
            assert (await phone.get("/")).status_code == 200


# ----- what it doesn't open ----------------------------------------------------------------


async def ask(client: httpx.AsyncClient, route: str) -> httpx.Response:
    method, _, path = route.partition(" ")
    path = re.sub(r"\{\w+:int\}", "1", path)
    return await client.request(method, re.sub(r"\{\w+\}", "x", path), json={})


async def test_no_page_of_the_admins_opens_even_for_an_admin(wall: Scenario) -> None:
    """Every route there is, so a new admin page is refused without anyone remembering it."""
    admins = 0
    async with web_client(wall) as phone, web_client(wall) as frame:
        await sign_in(wall, phone, "Husband")
        await visiting(wall, frame, "Erin")
        for route in routes_of(wall):
            if route.startswith(("HEAD ", "* ")) or "logout" in route or "/visit/" in route:
                continue
            if "Admins only" not in (await ask(phone, route)).text:
                continue
            admins += 1
            answer = await ask(frame, route)
            assert answer.status_code == 403 and OWN_PHONE in answer.text, route
    assert admins > 40


@pytest.mark.parametrize(
    "path",
    ["/accounts", "/accounts/add", "/ai", "/passkeys", "/recovery", "/auth/google", "/modules",
     "/family", "/settings/household", "/settings/server", "/wall/frames"],
)  # fmt: skip
async def test_accounts_keys_and_sign_ins_are_for_their_own_phone(
    wall: Scenario, path: str
) -> None:
    async with web_client(wall) as frame:
        await visiting(wall, frame, "Erin")
        answer = await frame.get(path)
        assert answer.status_code == 403 and OWN_PHONE in answer.text
        assert "Erin's Themi" in answer.text  # and Done is still there


async def test_a_visit_never_becomes_a_signed_in_screen(chatting: Scenario) -> None:
    auth = WebAuth(chatting.app.store)
    async with web_client(chatting) as frame:
        csrf = await visiting(chatting, frame, "Erin")
        token = auth.create_link_token(chatting.member("Erin"))
        assert (await frame.post(f"/login/{token}")).status_code == 403
        await frame.get(f"/session?ticket={token}")
        assert auth.link_is_valid(token)
        ticket = await frame.post("/session/ticket", headers={"X-CSRF-Token": csrf})
        assert ticket.status_code == 403
        assert frame.cookies[COOKIE_NAME].startswith(VISIT)
        await frame.post("/chat", data={"csrf": csrf, "text": "/site"})
        page = await frame.get("/chat")
        assert page.status_code == 200 and "/login/" not in page.text


async def test_no_admin_links_or_forms_are_drawn(chatting: Scenario) -> None:
    async with web_client(chatting) as frame:
        await visiting(chatting, frame, "Erin")
        for path in ("/", "/more", "/settings", "/tasks", "/chat"):
            page = await frame.get(path)
            assert page.status_code == 200, path
            for link in ('href="/modules', 'href="/family', 'href="/wall/frames', "Sign out"):
                assert link not in page.text, (path, link)


def test_what_is_refused_goes_by_whole_parts_of_the_address() -> None:
    assert refused("/accounts", "", ()) and refused("/accounts/3/move", "", ())
    assert not refused("/accountsish", "", ()) and not refused("/airing", "", ())
    assert refused("/safeway/connect", "", ("/safeway/connect",))
    assert not refused("/safeway", "", ("/safeway/connect",))
    # a visit to one part of the site opens that part, and can be ended
    assert not refused("/session/state", "/session", ())
    assert refused("/", "/session", ()) and refused("/chat", "/session", ())
    assert not refused("/visit/done", "/session", ())
    assert not refused("/static/themi.css", "/session", ())


def test_commands_that_answer_with_a_link() -> None:
    assert refused_command("/site") and refused_command(" /LINK gmail")
    assert refused_command("/site@themi_bot")
    assert not refused_command("what's /site?") and not refused_command("")


# ----- the wall under it --------------------------------------------------------------------


async def test_the_wall_is_still_everyones_screen(wall: Scenario) -> None:
    """A frame's token, not the visitor's, and nobody's own page: as with no visit."""
    async with web_client(wall) as frame:
        await paired(wall, frame)
        before = (await frame.get("/wall")).text
        await visiting(wall, frame, "Husband")
        during = (await frame.get("/wall")).text
        assert csrf_in(during) == csrf_in(before)
        assert "Husband's Themi" not in during


def csrf_in(page: str) -> str:
    found = re.search(r'X-CSRF-Token": "([^"]+)"', page)
    return found[1] if found else csrf_of(page)


def test_old_visits_are_cleared_away(scenario: Scenario) -> None:
    auth = WebAuth(scenario.app.store)
    old = auth.start_visit(scenario.member("Erin"), "Wall", "wall:1", "/wall")
    clock.advance(timedelta(hours=2))
    assert auth.session(old) is None and auth.visit_back(old) == "/wall"
    clock.advance(timedelta(days=2))
    auth.start_visit(scenario.member("Erin"), "Wall", "wall:1", "/wall", longest=timedelta(1))
    assert auth.visit_back(old) is None
