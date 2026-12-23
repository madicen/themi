"""WS14: Maintenance grouped by when it's due, with who looks after it and the months it's done
in; Done today on the row, with Undo; a note for next time shown the next time; Not this week.
The clock starts on Wednesday 21 October 2026, 09:00 (Los Angeles)."""

from __future__ import annotations

import re
from datetime import date, timedelta

import httpx

from tests.fixtures.web import sign_in, undo_of
from tests.scenarios.harness import Scenario
from tests.scenarios.test_maintenance import add, maintenance

TODAY = date(2026, 10, 21)


def group_of(page: str, item_id: int) -> str:
    at = page.index(f'id="item-{item_id}"')
    return re.findall(r"<h2>([^<]+)</h2>", page[:at])[-1]


def row_of(page: str, item_id: int) -> str:
    start = page.index(f'id="item-{item_id}"')
    end = page.find('<div class="row-item', start + 1)
    return page[start : end if end > 0 else len(page)]


def text(page: str) -> str:
    return page.replace("&#39;", "'")


async def test_the_groups_at_a_frozen_date(scenario: Scenario, site: httpx.AsyncClient) -> None:
    due = await add(scenario, "Change the furnace filter", 90, last_done=TODAY - timedelta(days=95))
    soon = await add(scenario, "Clean the gutters", 60, last_done=TODAY - timedelta(days=45))
    later = await add(scenario, "Service the boiler", 330, last_done=date(2026, 2, 1),
                      owner="Husband")  # fmt: skip
    next_year = await add(scenario, "Fertilize the trees", 180, months=(3, 4, 5),
                          last_done=date(2026, 5, 1))  # fmt: skip
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/maintenance")).text
    assert group_of(page, due.id) == "Due now"
    assert group_of(page, soon.id) == "Coming up"
    assert group_of(page, later.id) == "Later this year"
    assert group_of(page, next_year.id) == "Next year"
    boiler = row_of(page, later.id)
    assert 'class="avatar small tone-' in boiler and "Husband looks after it" in boiler
    strip = row_of(page, next_year.id)
    strip = strip[strip.index('class="month-strip"') :][:800]
    assert strip.count('class="on"') == 3  # March to May


async def test_done_today_on_the_row_and_its_undo(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    item = await add(scenario, last_done=TODAY - timedelta(days=95))
    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get("/maintenance")).text
    actions = row_of(page, item.id)
    actions = actions[actions.index("row-actions") :]
    assert f'action="/maintenance/{item.id}/done"' in actions  # without opening it
    done = await site.post(f"/maintenance/{item.id}/done", data={"csrf": csrf, "from": "row"})
    assert done.headers["location"] == f"/maintenance#item-{item.id}"
    assert maintenance(scenario).last_done(item) == TODAY
    page = text((await site.get(done.headers["location"])).text)
    assert group_of(page, item.id) != "Due now"
    action, fields = undo_of(page)
    assert action == f"/maintenance/{item.id}/undone"
    await site.post(action, data={"csrf": csrf, **fields})
    assert maintenance(scenario).last_done(item) == TODAY - timedelta(days=95)
    page = text((await site.get("/maintenance")).text)
    assert group_of(page, item.id) == "Due now"


async def test_only_whats_due_has_done_today_on_the_row(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    item = await add(scenario, last_done=TODAY - timedelta(days=10))
    await sign_in(scenario, site, "Erin")
    row = row_of((await site.get("/maintenance")).text, item.id)
    assert 'value="row"' not in row


async def test_a_note_for_next_time_shown_next_time(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    item = await add(scenario, last_done=TODAY - timedelta(days=95))
    csrf = await sign_in(scenario, site, "Erin")
    note = "Used the 16x25; two left in the garage"
    await site.post(f"/maintenance/{item.id}/done", data={"csrf": csrf, "notes": note})
    page = text((await site.get(f"/maintenance?open={item.id}")).text)
    row = row_of(page, item.id)
    assert "From last time:</strong> Used the 16x25; two left in the garage" in row
    assert "The last times" in row


async def test_not_this_week(scenario: Scenario, site: httpx.AsyncClient) -> None:
    item = await add(scenario, last_done=TODAY - timedelta(days=95))
    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get(f"/maintenance?open={item.id}")).text
    assert f'action="/maintenance/{item.id}/later"' in row_of(page, item.id)
    said = await site.post(f"/maintenance/{item.id}/later", data={"csrf": csrf})
    assert said.status_code == 303
    assert item not in maintenance(scenario).due()  # not offered this week
    assert maintenance(scenario).due(TODAY + timedelta(days=8))  # and again after
    page = text((await site.get("/maintenance")).text)
    assert "Not this week: Themi asks about Change the furnace filter again in a week." in page
    row = row_of(page, item.id)
    assert '<span class="chip">Not this week</span>' in row
    assert f'action="/maintenance/{item.id}/later"' not in row
