"""MP10, MP11: the Modules page's two sides. Yours is what's on, by group, with what needs
someone first; Browse is everything Themi could help with."""

from __future__ import annotations

import re

import httpx
import pytest

from tests.fixtures.web import sign_in, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_modules_page import admin_site, card_of
from themi.config import available_modules, parse_config
from themi.modules import StartReport
from themi.modules.store import Draft, DraftStore


def report(scenario: Scenario, *on: str) -> StartReport:
    """As if Themi had started with these."""
    made = StartReport(template="empty")
    for name in on:
        made.note(name, "on", available_modules()[name].kind)
    scenario.app.services.start_report = made
    added = [f"+{n}" for n in on if n != "gemini"]  # the empty template has it
    scenario.app.services.instance_config = parse_config({"template": "empty", "modules": added})
    return made


def group_of_yours(page: str, group: str) -> str:
    part = page.split(f'<section class="my-group" id="group-{group}"', 1)[1]
    return part.split("</section>", 1)[0]


async def test_yours_has_whats_on_and_browse_leads_to_the_rest(scenario: Scenario) -> None:
    report(scenario, "gemini", "tasks", "lists")
    async with admin_site(scenario) as site:
        page = (await site.get("/modules")).text
    assert 'aria-current="page">Yours</a>' in page
    assert 'id="module-tasks"' in page and 'id="module-groceries"' not in page
    assert 'id="group-cooking"' not in page  # nothing on in it
    tasks = group_of_yours(page, "tasks")
    assert re.search(r'href="/modules/group/tasks"[^>]*>2 of \d+ on</a>', tasks)
    assert "more to look at" in page and 'href="/modules/browse">Browse</a>' in page


async def test_a_long_group_shows_six_and_the_rest_in_place(scenario: Scenario) -> None:
    async with admin_site(scenario) as site:
        page = (await site.get("/modules")).text
    tasks = group_of_yours(page, "tasks")
    first, rest = tasks.split('<details class="show-rest">')
    assert first.count('class="menu-entry"') == 6
    more = rest.count('class="menu-entry"')
    assert more > 1 and f"<summary>Show {more} more</summary>" in rest
    body_doubling = group_of_yours(page, "body_doubling")
    assert "show-rest" not in body_doubling  # seven or fewer are all there


async def test_what_needs_a_step_says_it_and_links_to_it(scenario: Scenario) -> None:
    made = report(scenario, "gemini", "tasks", "roborock")
    made.note("ourgroceries", "not_set_up", "connector", "its settings aren't there")
    made.note("travel", "failed", "connector", "bad key")

    class Unlinked:
        name = "roborock"

        def accounts_linked(self, services: object) -> bool:
            return False

    scenario.app.modules.append(Unlinked())  # type: ignore[arg-type]
    async with admin_site(scenario) as site:
        page = (await site.get("/modules")).text
    broken, steps = page.split('id="attention"', 1)[1].split("Almost working", 1)
    assert "bad key" in broken and page.count("bad key") == 1  # said once on the page
    steps = steps.split("</section>", 1)[0]
    assert "Link the Roborock account." in steps
    assert 'href="/modules/roborock#accounts"' in steps
    assert 'href="/modules/ourgroceries#server"' in steps
    assert "Needs an account linked" in card_of(page, "roborock")


async def test_a_search_finds_whats_off_too_from_either_side(scenario: Scenario) -> None:
    report(scenario, "gemini", "tasks")
    async with admin_site(scenario) as site:
        for path in ("/modules", "/modules/browse"):
            page = (await site.get(path, params={"q": "Roborock"})).text
            assert "1 match for" in page and "Turn on" in card_of(page, "roborock")
        nothing = (await site.get("/modules", params={"q": "zeppelin"})).text
        assert "No module matches" in nothing


async def test_a_search_results_switch_comes_back_to_the_search(scenario: Scenario) -> None:
    async with web_client(scenario) as site:
        csrf = await sign_in(scenario, site, "Erin")
        done = await site.post(
            "/modules/safeway/switch",
            data={"csrf": csrf, "to": "off", "back": "find:safe way"},
        )
        assert done.headers["location"] == "/modules?q=safe%20way#module-safeway"
        for odd in ("group:nowhere", "find:", "https://example.com", "//example.com"):
            done = await site.post(
                "/modules/travel/switch", data={"csrf": csrf, "to": "on", "back": odd}
            )
            assert done.headers["location"].startswith("/modules/travel"), odd
            await site.post("/modules/undo", data={"csrf": csrf})


async def test_browse_has_the_shelves_and_every_group(scenario: Scenario) -> None:
    report(scenario, "gemini", "tasks", "recipes", "google")
    async with admin_site(scenario) as site:
        page = (await site.get("/modules/browse")).text
    ready = page.split("<h2>Ready when you are</h2>", 1)[1].split("</section>", 1)[0]
    yours = page.split("<h2>If you have one of these</h2>", 1)[1].split("</section>", 1)[0]
    assert 1 <= ready.count('class="card module"') <= 4
    assert yours.count('class="card module"') == 4
    assert yours.count("tint-apricot") == 4  # devices first
    assert page.count('class="card group-tile"') == 17
    assert 'href="/modules/group/cooking"' in page and "1 of 8 on" in page
    for pushy in ("recommended", "popular", "missing", "don&#39;t miss", "trending"):
        assert pushy not in page.lower()


async def test_an_empty_shelf_isnt_there(scenario: Scenario) -> None:
    scenario.app.services.instance_config = parse_config(
        {"template": "empty", "modules": [f"+{n}" for n in available_modules() if n != "gemini"]}
    )
    async with admin_site(scenario) as site:
        page = (await site.get("/modules/browse")).text
    assert "Ready when you are" not in page and "If you have one of these" not in page
    assert "Everything, by what it helps with" in page


async def test_a_groups_page_offers_the_rest_of_it(scenario: Scenario) -> None:
    report(scenario, "gemini", "recipes", "google")
    async with admin_site(scenario) as site:
        page = (await site.get("/modules/group/cooking")).text
        gone = await site.get("/modules/group/nowhere")
    assert 'href="/modules/group/cooking?to=on">Turn on the other 7…</a>' in page
    assert 'href="/modules/group/cooking?to=off">Turn off the group…</a>' in page
    assert "1 of 8 on" in page
    assert gone.headers["location"] == "/modules"


async def test_a_change_waiting_is_on_yours(scenario: Scenario) -> None:
    report(scenario, "gemini", "tasks")
    DraftStore(scenario.app.db).save(Draft(modules={"weather": True}), None)
    async with admin_site(scenario) as site:
        page = (await site.get("/modules")).text
    assert "Waiting for restart" in card_of(page, "weather")


async def test_the_pages_are_for_admins(scenario: Scenario, site: httpx.AsyncClient) -> None:
    await sign_in(scenario, site, "Husband")
    for path in ("/modules", "/modules/browse", "/modules/group/cooking"):
        assert (await site.get(path)).status_code == 403


@pytest.mark.parametrize("taken", ["browse", "group", "restart", "template", "undo", "last-good"])
def test_no_module_is_named_like_one_of_the_pages(taken: str) -> None:
    assert taken not in available_modules()
