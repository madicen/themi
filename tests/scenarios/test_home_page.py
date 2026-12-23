"""WS2: Home as the mock draws it: a greeting and the day in one line, what needs you on the
left (a question answered on its card, the list with round ticks), what's happening on the
right (today in each calendar's colour, groceries and the Safeway cart)."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.wiring import family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import csrf_of, flash, sign_in, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_day_summary import linked
from tests.scenarios.test_safeway import on_the_list
from tests.scenarios.test_task_rows_site import board
from tests.scenarios.test_today_page import erins_dentist
from tests.scenarios.test_web_chat import signed_in
from themi.app import build_app
from themi.standard.web_chat import WebChatModule
from themi.web.home_page import day_line, greeting

__all__ = ["linked"]


def _member(name: str) -> SimpleNamespace:
    return SimpleNamespace(name=name)


def test_the_greeting_follows_the_time_of_day() -> None:
    erin = _member("Erin")
    assert greeting(erin, datetime(2026, 12, 22, 8, tzinfo=UTC)) == "Morning, Erin"  # type: ignore[arg-type]
    assert greeting(erin, datetime(2026, 12, 22, 13, tzinfo=UTC)) == "Afternoon, Erin"  # type: ignore[arg-type]
    assert greeting(erin, datetime(2026, 12, 22, 19, tzinfo=UTC)) == "Evening, Erin"  # type: ignore[arg-type]


def test_the_line_on_the_day_counts_never_grades() -> None:
    no_weather = SimpleNamespace(maybe=lambda key: None)
    erin = _member("Erin")
    assert day_line(no_weather, erin, 0, 0) == "Nothing needs you right now."  # type: ignore[arg-type]
    assert day_line(no_weather, erin, 1, 5) == "1 thing wants a yes · 5 on your list today"  # type: ignore[arg-type]
    assert day_line(no_weather, erin, 2, 0) == "2 things want a yes"  # type: ignore[arg-type]


async def test_home_has_the_greeting_the_box_and_two_columns(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin = scenario.member("Erin")
    await board(scenario).create(
        erin, "Call the vet", "call", 1, assignee=erin, due_on=scenario.today()
    )
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/")).text
    assert re.search(r"<h1>(Morning|Afternoon|Evening), Erin</h1>", page)
    assert "1 on your list today" in page
    assert 'class="quick-box"' not in page  # no website chat in this household
    left, right = page.split('<div class="home-col">')[1:3]
    assert "Waiting on you" in left and "On your list" in left
    assert "Recently" in right.split("</div>\n</div>")[-1]  # under both columns, last
    assert "Groceries" in right and "On your list" not in right
    assert 'aria-label="Mark Call the vet done"' in left and 'class="round-tick' in left


async def test_a_tick_on_home_comes_back_home_with_undo(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin = scenario.member("Erin")
    task = await board(scenario).create(erin, "Post the parcel", "errand", 1, assignee=erin)
    await sign_in(scenario, site, "Erin")
    csrf = csrf_of((await site.get("/")).text)
    response = await site.post(f"/tasks/{task.id}/done", data={"csrf": csrf, "back": "home"})
    assert response.headers["location"] == "/"
    page = await flash(site, "/")
    assert 'class="toast"' in page and f'action="/tasks/{task.id}/undo"' in page
    assert 'name="back" value="home"' in page


async def test_a_question_is_answered_on_its_card(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    on_the_list(scenario, "oat milk")
    await sign_in(scenario, site, "Erin")
    csrf = csrf_of((await site.get("/")).text)
    await site.post("/safeway/fill", data={"csrf": csrf})  # always a yes card
    page = (await site.get("/")).text
    card = page[page.index('class="card action"') :]
    card = card[: card.index("</article>")]
    assert "Oat milk for the Safeway cart" in card
    assert 'class="tile tint-' in card  # its module's icon, in its group's colour
    assert "Change it" in card and "/chat?say=" in card and "Not now" in card
    action = re.search(r'action="/actions/(\d+)/approve"', card)
    assert action is not None
    answered = await site.post(
        f"/actions/{action.group(1)}/approve", data={"csrf": csrf}, headers={"HX-Request": "true"}
    )
    assert 'class="result"' in answered.text and "Safeway" in answered.text  # what happened


async def test_groceries_on_home_and_the_safeway_cart(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/")).text
    assert "The list is empty." in page and "Fill the Safeway cart" not in page
    on_the_list(scenario, "eggs", "bread")
    page = (await site.get("/")).text
    assert 'aria-label="Got eggs: take it off the list"' in page
    assert 'action="/safeway/fill"' in page and 'action="/groceries/add"' in page


async def test_with_the_website_chat_the_box_asks_themi(family: SeededFamily) -> None:
    modules = [m for m in family_modules() if m.name != "telegram"] + [WebChatModule()]
    app = build_app(family.db, family.store.cipher, None, modules=modules)
    erin = family.erin
    async with web_client(SimpleNamespace(app=app)) as chat_site:  # type: ignore[arg-type]
        await signed_in(chat_site, app, erin)
        page = (await chat_site.get("/")).text
        assert 'class="quick-box"' in page and 'action="/chat"' in page
        chat = (await chat_site.get("/chat?say=About%20the%20cart%3A%20")).text
        assert ">About the cart: </textarea>" in chat  # "Change it" starts the box


async def test_today_is_a_list_in_each_calendars_colour(
    scenario: Scenario, linked: FakeGcal, site: httpx.AsyncClient
) -> None:
    await erins_dentist(scenario, linked)
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/")).text
    row = page[page.index('class="today-row') :]
    row = row[: row.index("</div>")]
    assert "tone-p0" in row and "Dentist &lt;3&gt;" in row and "10" in row
    assert "The morning picture" in page and "<svg" in page
