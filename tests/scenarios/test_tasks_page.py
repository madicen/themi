"""WS3: the Tasks page: by when with counts, add from the top with the date heard, steps
ticked in place, put off, the Mine / Shared filter and the fold for others' tasks."""

from __future__ import annotations

import re
from datetime import timedelta

import httpx

from tests.fixtures.web import csrf_of, flash, sign_in
from tests.scenarios.harness import START, Scenario
from tests.scenarios.test_task_rows_site import board, done
from themi.standard.places import day_named
from themi.web.task_pages import title_without_day

TZ = START.tzinfo


def heads(page: str) -> list[tuple[str, int]]:
    found = re.findall(r'<h2 class="section-head">([^<]+?) <span class="count">(\d+)</span>', page)
    return [(h, int(n)) for h, n in found]


async def post(site: httpx.AsyncClient, path: str, **data: str) -> httpx.Response:
    csrf = csrf_of((await site.get("/tasks")).text)
    return await site.post(path, data={"csrf": csrf, **data})


async def test_grouped_by_when_with_counts_and_was_due_an_amber_chip(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin = scenario.member("Erin")
    today = scenario.today()
    tb = board(scenario)
    await tb.create(
        erin, "Return the library books", "errand", 1, today - timedelta(days=2), assignee=erin
    )
    await tb.create(erin, "Post the parcel", "errand", 1, today, assignee=erin)
    await tb.create(erin, "Book the dentist", "call", 1, today + timedelta(days=30), assignee=erin)
    await tb.create(erin, "Sort the loft", "physical", 1, assignee=erin)
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/tasks")).text
    assert heads(page) == [("Was due", 1), ("Today", 1), ("Later", 1), ("No date", 1)]
    was = (today - timedelta(days=2)).strftime("%a %-d %b")
    assert f'<span class="chip warn">Was due {was}</span>' in page
    assert "chip bad" not in page and ">Overdue<" not in page
    assert "Due today" in page and "2 on your list" not in page
    assert "4 on your list, 2 due today" in page


async def test_group_by_is_a_segmented_control_that_saves(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/tasks")).text
    assert '<form method="post" action="/tasks/grouping" class="seg"' in page
    assert re.search(r'<button name="group" value="due" aria-current="true">', page)
    await post(site, "/tasks/grouping", group="none")
    page = (await site.get("/tasks")).text
    assert re.search(r'<button name="group" value="none" aria-current="true">', page)


async def test_the_date_heard_before_add_and_none(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await sign_in(scenario, site, "Erin")
    day = day_named("call the vet friday", scenario.today())
    assert day is not None
    heard = (await site.get("/tasks/heard", params={"text": "Call the vet Friday"})).text
    assert f"Due {day:%a %-d %b}" in heard
    assert ">No date<" in (await site.get("/tasks/heard", params={"text": "Call the vet"})).text
    assert (
        await site.get("/tasks/heard", params={"text": " "})
    ).text == '<span id="heard" class="heard"></span>'


def test_the_day_comes_off_the_title() -> None:
    assert title_without_day("Call the vet Friday") == "Call the vet"
    assert title_without_day("call the vet on friday.") == "Call the vet"
    assert title_without_day("tomorrow post the parcel") == "Post the parcel"


async def test_a_task_added_from_the_page_with_a_date(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    """Erin types it at the top; it's hers, due the day she named, and on her list."""
    erin = scenario.member("Erin")
    await sign_in(scenario, site, "Erin")
    response = await post(site, "/tasks/add", text="Call the vet Friday")
    assert response.status_code == 303
    day = day_named("friday", scenario.today())
    assert day is not None
    (task,) = [t for t in board(scenario).open_for(erin) if t.title == "Call the vet"]
    assert task.due_on == day and task.assignee == erin.id and task.kind == "call"
    page = await flash(site, response.headers["location"])
    assert f"Added Call the vet, due {day:%a %-d %b}." in page
    assert f'id="task-{task.id}"' in page
    empty = await post(site, "/tasks/add", text="  ")
    assert "Type what the task is first." in await flash(site, empty.headers["location"])


async def test_a_step_ticked_and_unticked_in_place(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin = scenario.member("Erin")
    task = await board(scenario).create(
        erin, "Clean the bird cage", "physical", 1, assignee=erin,
        steps=("Take the bird out", "Swap the paper"),
    )  # fmt: skip
    await sign_in(scenario, site, "Erin")
    response = await post(site, f"/tasks/{task.id}/steps/1", done="1")
    assert response.headers["location"] == f"/tasks?open={task.id}#task-{task.id}"
    assert board(scenario).get(task.id).steps_done == frozenset({1})
    page = (await site.get(response.headers["location"])).text
    row = page[page.index(f'id="task-{task.id}"') :]
    assert row.index("<details open>") < 40
    assert 'class="step ticked" aria-pressed="true">Swap the paper' in row
    await post(site, f"/tasks/{task.id}/steps/1", done="0")
    assert board(scenario).get(task.id).steps_done == frozenset()


async def test_put_off_to_each_choice(scenario: Scenario, site: httpx.AsyncClient) -> None:
    erin = scenario.member("Erin")
    tb = board(scenario)
    today = scenario.today()
    task = await tb.create(erin, "Post the parcel", "errand", 1, today, assignee=erin)
    await sign_in(scenario, site, "Erin")
    response = await post(site, f"/tasks/{task.id}/later", when="tomorrow")
    assert response.status_code == 303
    until = tb.put_off_until(tb.get(task.id))
    assert until is not None and until.astimezone(TZ).date() == today + timedelta(days=1)
    await post(site, f"/tasks/{task.id}/later", when="week")
    until = tb.put_off_until(tb.get(task.id))
    assert until is not None
    monday = today + timedelta(days=7 - today.weekday())
    assert until.astimezone(TZ).date() == monday
    picked = today + timedelta(days=10)
    await post(site, f"/tasks/{task.id}/later", when="day", day=picked.isoformat())
    until = tb.put_off_until(tb.get(task.id))
    assert until is not None and until.astimezone(TZ).date() == picked
    bad = await post(site, f"/tasks/{task.id}/later", when="day", day=today.isoformat())
    assert "Pick a day after today." in await flash(site, bad.headers["location"])


async def test_mine_and_shared_and_the_others_initial(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin = scenario.member("Erin")
    tb = board(scenario)
    own = await tb.create(erin, "Post the parcel", "errand", 1, assignee=erin)
    both = await tb.create(erin, "Clean the kitchen", "physical", 1, assignee=erin)
    await tb.reassign(both.id, None, shared=True)
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/tasks")).text
    assert "On both your lists" not in page
    row = page[page.index(f'id="task-{both.id}"') :]
    row = row[: row.index("</summary>")]
    assert re.search(
        r'class="who tone-p\d" title="On Husband\'s list too"><span aria-hidden="true">H</span>',
        row,
    )
    mine = (await site.get("/tasks?show=mine")).text
    assert f'id="task-{own.id}"' in mine and f'id="task-{both.id}"' not in mine
    shared = (await site.get("/tasks?show=shared")).text
    assert f'id="task-{both.id}"' in shared and f'id="task-{own.id}"' not in shared
    assert '<a href="/tasks?show=shared" aria-current="true">Shared</a>' in shared


async def test_what_you_added_for_someone_else_folds_at_the_bottom(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin, michael = scenario.member("Erin"), scenario.member("Husband")
    task = await board(scenario).create(erin, "Fix the gate", "physical", 1, assignee=michael)
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/tasks")).text
    fold = page[page.index('<details class="fold">') :]
    assert 'You added for someone else <span class="count">1</span>' in fold
    assert f'id="task-{task.id}"' in fold and "For Husband" in fold
    assert f'action="/tasks/{task.id}/later"' not in fold  # theirs to put off


async def test_tick_then_undo_from_the_tasks_page(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin = scenario.member("Erin")
    task = await board(scenario).create(erin, "Post the parcel", "errand", 1, assignee=erin)
    await sign_in(scenario, site, "Erin")
    await done(site, task.id)
    page = await flash(site, "/tasks")
    assert f'action="/tasks/{task.id}/undo"' in page
