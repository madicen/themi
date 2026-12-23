"""WS1: the pieces the reworked pages share, and the Undo toast after Done."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import httpx
from jinja2 import Environment, FileSystemLoader

import themi.web
from tests.fixtures.web import csrf_of, flash, sign_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_task_rows_site import board, done
from themi.standard.repeat import parse
from themi.web.kit import Undo


def _undo_fields(page: str) -> tuple[str, dict[str, str]]:
    toast = page[page.index('class="toast"') :]
    toast = toast[: toast.index("</div>")]
    action = re.search(r'action="([^"]+)"', toast)
    assert action is not None, toast
    fields = dict(re.findall(r'name="(\w+)" value="([^"]*)"', toast))
    return action.group(1), fields


async def test_done_offers_undo_and_undo_puts_it_back(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin = scenario.member("Erin")
    task = await board(scenario).create(erin, "Post the parcel", "errand", 1, assignee=erin)
    await sign_in(scenario, site, "Erin")
    await done(site, task.id)
    page = await flash(site, "/tasks")
    assert 'class="toast"' in page and "Marked done: Post the parcel." in page
    action, fields = _undo_fields(page)
    assert action == f"/tasks/{task.id}/undo"
    response = await site.post(action, data=fields)
    assert "Post the parcel is back on the list." in await flash(site, response.headers["location"])
    assert board(scenario).get(task.id).status == "open"
    again = await site.post(action, data=fields)  # twice is harmless
    assert "stays as it is" in await flash(site, again.headers["location"])
    assert board(scenario).get(task.id).status == "open"


async def test_an_old_undo_doesnt_take_back_a_newer_round(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin = scenario.member("Erin")
    bins = await board(scenario).create(erin, "Bring bins in", "physical", 1, assignee=erin)
    await board(scenario).set_schedule(
        bins.id, erin, repeat=parse("every Wednesday", scenario.today())
    )
    due = board(scenario).get(bins.id).due_on
    await sign_in(scenario, site, "Erin")
    await done(site, bins.id)
    _, first = _undo_fields(await flash(site, "/tasks"))
    await done(site, bins.id)  # the next round too
    _, second = _undo_fields(await flash(site, "/tasks"))
    old = await site.post(f"/tasks/{bins.id}/undo", data=first)
    assert "stays as it is" in await flash(site, old.headers["location"])
    assert len([r for r in board(scenario).runs(bins.id) if not r.missed]) == 2
    await site.post(f"/tasks/{bins.id}/undo", data=second)
    await site.post(f"/tasks/{bins.id}/undo", data=first)
    assert board(scenario).get(bins.id).due_on == due  # both rounds taken back, newest first
    assert [r for r in board(scenario).runs(bins.id) if not r.missed] == []


async def test_htmx_gets_the_row_and_the_toast(scenario: Scenario, site: httpx.AsyncClient) -> None:
    erin = scenario.member("Erin")
    task = await board(scenario).create(erin, "Post the parcel", "errand", 1, assignee=erin)
    await sign_in(scenario, site, "Erin")
    response = await done(site, task.id, **{"HX-Request": "true"})
    assert response.text.startswith('<div class="row-item row-done"')
    assert 'id="toast"' in response.text and 'hx-swap-oob="true"' in response.text
    assert f'action="/tasks/{task.id}/undo"' in response.text


async def test_undo_only_for_someone_who_could_tick_it(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin = scenario.member("Erin")
    task = await board(scenario).create(erin, "Erin's own errand", "errand", 1, assignee=erin)
    await board(scenario).complete(task.id, erin)
    mark = board(scenario).done_mark(task.id)
    await sign_in(scenario, site, "Husband")
    csrf = csrf_of((await site.get("/tasks")).text)
    response = await site.post(f"/tasks/{task.id}/undo", data={"csrf": csrf, "mark": mark})
    assert "isn&#39;t one you can change" in await flash(site, response.headers["location"])
    assert board(scenario).get(task.id).status == "done"


def test_an_undo_from_its_cookie_is_only_ever_one_of_this_sites_paths() -> None:
    good = Undo("/tasks/3/undo", {"mark": "run:4"})
    assert Undo.decoded(good.encoded()) == good
    assert Undo.decoded(Undo("https://elsewhere.example/x", {}).encoded()) is None
    assert Undo.decoded(Undo("//elsewhere.example/x", {}).encoded()) is None
    assert Undo.decoded("not json") is None and Undo.decoded(None) is None


def test_the_pieces_render() -> None:
    folder = Path(themi.web.__file__).parent / "templates"
    env = Environment(loader=FileSystemLoader(folder), autoescape=True)
    macros: Any = env.get_template("_page.html").module
    head = str(macros.page_head("Tasks", "6 on your list", ("/tasks#add", "Add a task")))
    assert "<h1>Tasks</h1>" in head and 'href="/tasks#add"' in head
    seg = str(macros.segmented("Group by", [("/tasks?group=due", "When", True),
                                             ("/tasks?group=kind", "Kind", False)]))  # fmt: skip
    assert 'aria-label="Group by"' in seg and seg.count('aria-current="true"') == 1
    tick = str(macros.tick("/tasks/3/done", "Mark Call the vet done", "c", back="tasks"))
    assert 'aria-label="Mark Call the vet done"' in tick and 'hx-post="/tasks/3/done"' in tick
    search = str(macros.search_box("Find a task", "q", "vet"))
    assert 'method="get"' in search and 'name="q"' in search and 'value="vet"' in search


async def test_undo_takes_back_only_that_dones_energy_signal(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin = scenario.member("Erin")
    bins = await board(scenario).create(erin, "Bring bins in", "physical", 1, assignee=erin)
    await board(scenario).set_schedule(
        bins.id, erin, repeat=parse("every Wednesday", scenario.today())
    )

    def signals() -> int:
        return scenario.app.db.scalar(
            "SELECT COUNT(*) FROM energy_signals WHERE source = 'done' AND note = ?",
            ("did: Bring bins in",),
        )

    await board(scenario).complete(bins.id, erin)  # last week's, say
    await sign_in(scenario, site, "Erin")
    await done(site, bins.id)
    assert signals() == 2
    _, fields = _undo_fields(await flash(site, "/tasks"))
    await site.post(f"/tasks/{bins.id}/undo", data=fields)
    assert signals() == 1
