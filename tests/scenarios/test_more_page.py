"""ST3, ST4: every page is on More under a heading its module gives it, and the pages there
show their module's settings from its model."""

from __future__ import annotations

import re
from typing import Any

import httpx
import pytest

from tests.fixtures.family import adults
from tests.fixtures.web import csrf_of, sign_in, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_golden import CONNECTORS, routes_of
from themi.config import available_modules
from themi.modules import icons
from themi.modules.groups import HOUSE_HEADING
from themi.web.action_rows import CORE_ACTIONS, action_groups
from themi.web.site import CORE_MENU, Menu
from themi_home.takeout import TakeoutSettings
from themi_home.trips import TripsSettings
from themi_home.web_recipes import WebRecipesSettings

# Pages that aren't on More, and where each is opened from. A new page goes on More (a
# `MenuEntry` in `ctx.web`), or here with its reason.
ELSEWHERE = {
    "/more": "the bar",
    "/accounts/add": "/accounts (IN7)",
    "/app": "/wall/frames (AP3), on the frame itself",
    "/app/latest.json": "the Themi app's Update",
    "/app/themi.apk": "/app",
    "/settings/household": "a tab of /settings",
    "/settings/server": "a tab of /settings",
    "/passkeys": "/settings",
    "/chat/notifications": "/chat (AP8b)",
    "/manifest.webmanifest": "every page (AP8a)",
    "/sw.js": "every page (AP8a)",
    "/children/activities": "/children",
    "/children/baby": "/children",
    "/children/christmas": "/children",
    "/children/daycare": "/children",
    "/children/days": "/children",
    "/children/days/copy": "/children/days",
    "/children/help": "/children",
    "/children/home": "/children",
    "/children/jobs": "/children",
    "/children/routines": "/children",
    "/children/stories": "an old address, which leads to /stories (SY1)",
    "/spending/business.csv": "/spending",
    "/modules/browse": "/modules",
    "/modules/restart": "/modules",
    "/modules/restart/status": "/modules/restart",
    "/tasks/heard": "/tasks (WS3: the date heard as you type a task)",
    "/session": "a session's own link, in chat",
    "/session/cook/view": "/session",
    "/session/state": "/session",
    "/session/view": "/session",
    "/session/manifest.webmanifest": "/session",
    "/modules/private": "/modules (TP4)",
    "/modules/templates": "/modules (TP5)",
    "/recipes/add": "/recipes (TP11)",
    "/recipes/type": "/recipes/add",
    "/recipes/export": "/recipes (the cookbook's download)",
    "/recipes/kitchen": "an old address, which leads to /session",
    "/recipes/kitchen/state": "an old address, which leads to /session",
    "/ai/timing": "an old address, which leads to /dev",
    "/claim": "a new Themi's first visit",
    "/claim/numbers": "a new Themi's first visit",
    "/claim/key": "a new Themi's first visit",
    "/recovery": "signing in",
    "/signed-out": "signing in",
    "/health": "no page: the server's check",
}
NOT_PAGES = ("/api/", "/auth/", "/wall")


def menu_of(scenario: Scenario) -> Menu:
    pages = scenario.app.services.web_pages
    return Menu([*CORE_MENU, *(e for p in pages for e in p.menu)])


@pytest.mark.usefixtures(*CONNECTORS)
async def test_every_page_is_on_more_or_says_where_it_is(scenario: Scenario) -> None:
    menu = menu_of(scenario)
    paths = {r.removeprefix("GET ") for r in routes_of(scenario) if r.startswith("GET ")}
    pages = {p for p in paths if "{" not in p and not p.startswith(NOT_PAGES)}
    assert pages - set(menu.by_href) - set(ELSEWHERE) == set()


@pytest.mark.usefixtures(*CONNECTORS)
async def test_every_entry_has_a_heading_and_an_icon_of_its_own_choosing(
    scenario: Scenario,
) -> None:
    for entry in menu_of(scenario).entries:
        assert entry.main or entry.heading is not None, entry.href
        assert entry.icon and entry.icon != icons.OTHER, entry.href


@pytest.mark.usefixtures(*CONNECTORS)
async def test_no_heading_on_more_has_just_one_page(scenario: Scenario) -> None:
    menu = menu_of(scenario)
    for name in ("Erin", "Husband"):
        for heading, links in menu.more_groups(scenario.member(name)):
            assert len(links) > 1, heading


async def test_children_is_there_for_a_guardian(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    from datetime import date

    await sign_in(scenario, site, "Erin")
    assert 'href="/children"' not in (await site.get("/more")).text
    erin = scenario.member("Erin")
    store = scenario.app.store
    store.create_child(erin, "Allie", date(2026, 10, 1), guardians=adults(store))
    his_id = scenario.member("Husband").id
    store.db.execute("DELETE FROM member_guardians WHERE adult_id = ?", (his_id,))
    assert 'href="/children"' in (await site.get("/more")).text
    async with web_client(scenario) as his:
        await sign_in(scenario, his, "Husband")
        assert 'href="/children"' not in (await his.get("/more")).text


async def test_changing_the_bar_comes_back_to_it_open(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await sign_in(scenario, site, "Husband")
    page = (await site.get("/more")).text
    assert "<details open>" not in page and '<option value="/recipes">Recipes</option>' in page
    done = await site.post(
        "/more/bar", data={"csrf": csrf_of(page), "action": "pin", "href": "/recipes"}
    )
    page = (await site.get(done.headers["location"])).text
    assert "<details open>" in page and "The bar is full" in page


# ----- a page's settings --------------------------------------------------------------------


@pytest.mark.usefixtures(*CONNECTORS)
async def test_a_page_links_the_settings_that_shape_it(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    """Every link at a page's foot leads to a row that's there, and opens it."""
    await sign_in(scenario, site, "Erin")
    linked = 0
    for href in menu_of(scenario).by_href:
        if "#" in href or href.startswith(("/wall", "/settings")):
            continue
        page = (await site.get(href)).text
        if "Settings for this page:" not in page:
            continue
        foot = page[page.index("Settings for this page:") :]
        for where, row in re.findall(r'<a href="([^"?]+\?open=([^"#]+)#[^"]+)"', foot):
            settings = (await site.get(where)).text
            assert re.search(rf'id="{re.escape(row)}">\s*<details open>', settings), where
            linked += 1
    assert linked > 5


async def test_the_household_settings_links_are_an_admins(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await sign_in(scenario, site, "Husband")
    page = (await site.get("/takeout")).text
    assert "/settings/household" not in page
    assert "up to $60. An admin can change it." in page


@pytest.mark.parametrize(
    ("path", "model", "change"),
    [
        ("/takeout", TakeoutSettings, {"takeout.dinner_from": "17:30"}),
        ("/trips/setup", TripsSettings, {"trips.ready_days": "5"}),
    ],
)
async def test_a_setting_changed_on_its_page_is_the_only_one_changed(
    scenario: Scenario, site: httpx.AsyncClient, path: str, model: Any, change: dict[str, str]
) -> None:
    await sign_in(scenario, site, "Erin")
    store = scenario.app.store
    before = store.household(model)
    page = (await site.get(path)).text
    ((name, value),) = change.items()
    forms = re.findall(r'<form[^>]*class="settings-form setting-part">.*?</form>', page, re.S)
    (form,) = [f for f in forms if f'name="{name}"' in f]
    data = dict(re.findall(r'name="([^"]+)"[^>]*? value="([^"]*)"', form))
    assert data["shown"].split() == [n for n in data if "." in n]
    saved = await site.post("/settings/household", data={**data, **change})
    assert saved.headers["location"] == data["back"] and data["back"].startswith(path)
    field = name.partition(".")[2]
    after = store.household(model)
    assert str(getattr(after, field)) == value
    assert after.model_dump(exclude={field}) == before.model_dump(exclude={field})


@pytest.mark.parametrize(
    "back", ["https://example.com/#x", "//example.com#x", "/nowhere#x", "/takeout", ""]
)
async def test_saving_only_goes_back_to_one_of_themis_pages(
    scenario: Scenario, site: httpx.AsyncClient, back: str
) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    saved = await site.post("/settings/household", data={"csrf": csrf, "shown": "", "back": back})
    assert saved.headers["location"] == "/settings/household"


def test_a_household_that_turned_vegan_first_off_keeps_it_off(scenario: Scenario) -> None:
    """It was the cookbook's `diet`; the migration carries it over."""
    from importlib import resources

    store = scenario.app.store
    assert store.household(WebRecipesSettings).vegan
    sql = resources.files("themi_home") / "web_recipes_schema" / "0001_diet_setting.sql"
    store.db.execute(sql.read_text())
    assert store.household(WebRecipesSettings).vegan  # it was on: nothing to carry
    store.db.execute("UPDATE recipe_books SET diet = '' WHERE id = 1")
    store.db.execute(sql.read_text())
    assert not store.household(WebRecipesSettings).vegan


# ----- what Themi does alone ----------------------------------------------------------------


@pytest.mark.usefixtures(*CONNECTORS)
async def test_every_action_belongs_to_a_module(scenario: Scenario) -> None:
    """A category nobody declares would be under no heading; one declared and not there is
    a typing mistake."""
    known = available_modules()
    declared = {name for cls in known.values() for name in cls.actions} | set(CORE_ACTIONS)
    assert declared == {c.name for c in scenario.app.services.autonomy.categories()}


@pytest.mark.usefixtures(*CONNECTORS)
async def test_actions_are_under_headings_and_those_that_are_off_are_last(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    categories = scenario.app.services.autonomy.categories()
    running = {m.name for m in scenario.app.modules} - {"takeout", "noise_digest"}
    groups, off = action_groups(categories, available_modules().values(), running)
    under = {c.name: g.heading for g in groups for c in g.categories}
    assert under["server_control"] == HOUSE_HEADING
    assert under["cookbook_add"].title == "Kitchen"
    assert "email_archive_noise" in under  # email triage asks under it too
    assert "doordash_order" in {c.name for c in off}
    assert len(under) + len(off) == len(categories)

    await sign_in(scenario, site, "Erin")
    page = (await site.get("/tiers")).text
    shown = re.findall(r'id="tier-(\w+)"', page)
    assert sorted(shown) == sorted(c.name for c in categories)
    assert page.index("For modules that are off") > page.index('id="tier-music"')
