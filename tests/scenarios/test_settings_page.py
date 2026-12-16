"""ST1: every setting a module declares is on the Settings page and on the module's own
page, and saving changes only what a page showed."""

from __future__ import annotations

import re
from typing import Any

import httpx
import pytest
from pydantic import BaseModel

from tests.fixtures.web import sign_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_golden import CONNECTORS
from themi.accounts.setting import extra_of
from themi.config import available_modules
from themi.standard.breaks import BreaksPreferences
from themi.web.core_rows import CORE_ROWS
from themi.web.setting_rows import heading_of, own_row, places
from themi_google.travel import TravelPreferences
from themi_home.baby import BabySettings
from themi_home.fridge_device import FridgePreferences
from themi_home.leftovers import LeftoversPreferences
from themi_home.little import LittleSettings
from themi_home.spending import SpendingSettings

MODELS: list[tuple[str, type[Any]]] = [
    (name, model)
    for name, cls in sorted(available_modules().items())
    for model in (cls.preferences, cls.household)
    if model is not None
]


def form_of(page: str) -> dict[str, str]:
    """What a browser would send for the page's settings form, untouched."""
    form = page[page.index('class="settings settings-form"') :]
    form = form[: form.index("</form>")]
    data: dict[str, str] = {}
    for tag in re.findall(r"<input[^>]*>", form):
        name = re.search(r' name="([^"]+)"', tag)
        if name is None or ' form="' in tag:
            continue
        if 'type="checkbox"' in tag:
            if " checked" in tag:
                data[name[1]] = "on"
            continue
        value = re.search(r' value="([^"]*)"', tag)
        data[name[1]] = value[1] if value else ""
    for name_, body in re.findall(r'<select[^>]* name="([^"]+)"[^>]*>(.*?)</select>', form, re.S):
        chosen = re.search(r'value="([^"]*)"\s+selected', body)
        data[name_] = chosen[1] if chosen else ""
    for name_, body in re.findall(
        r'<textarea[^>]* name="([^"]+)"[^>]*>(.*?)</textarea>', form, re.S
    ):
        data[name_] = body
    return data


@pytest.mark.usefixtures(*CONNECTORS)
async def test_saving_the_page_untouched_turns_nothing_off(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    """The bug: three settings were only on the Modules page, and any save here read their
    missing checkboxes as unticked."""
    await sign_in(scenario, site, "Erin")
    saved = await site.post("/settings", data=form_of((await site.get("/settings")).text))
    assert saved.status_code == 303
    erin, store = scenario.member("Erin"), scenario.app.store
    assert store.preferences(erin.id, TravelPreferences).maps_link
    assert store.preferences(erin.id, LeftoversPreferences).fridge_in_morning
    assert store.preferences(erin.id, FridgePreferences).fridge_alerts
    for model in scenario.app.services.preference_models:
        assert store.preferences(erin.id, model) == model(), model


@pytest.mark.usefixtures(*CONNECTORS)
async def test_a_page_open_since_before_an_update_leaves_new_settings_alone(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await sign_in(scenario, site, "Erin")
    form = form_of((await site.get("/settings")).text)
    del form["maps_link"]  # the page is from before it
    form["shown"] = form["shown"].replace("travel.maps_link", "")
    form["break_extend_minutes"] = "25"
    await site.post("/settings", data=form)
    erin, store = scenario.member("Erin"), scenario.app.store
    assert store.preferences(erin.id, TravelPreferences).maps_link
    assert store.preferences(erin.id, BreaksPreferences).break_extend_minutes == 25


@pytest.mark.usefixtures(*CONNECTORS)
async def test_every_setting_is_on_settings_and_on_its_modules_page(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await sign_in(scenario, site, "Erin")
    mine = (await site.get("/settings")).text
    house = (await site.get("/settings/household")).text
    erin, checked = scenario.member("Erin"), 0
    for module in scenario.app.modules:
        own = (await site.get(f"/modules/{module.name}")).text
        for model, page, prefix in (
            (module.preferences, mine, ""),
            (module.household, house, f"{module.household.module}." if module.household else ""),
        ):
            if model is None:
                continue
            shown = getattr(model, "on_form", lambda *_: None)(scenario.app.services, erin)
            for name, info in model.model_fields.items():
                if shown is not None and name not in shown:
                    continue
                checked += 1
                where = extra_of(info).get("edited_on")
                wanted = f'href="{where}"' if where else f'name="{prefix}{name}"'
                assert page.count(wanted) == 1, f"{module.name}.{name} on Settings"
                wanted = f'href="{where}"' if where else f'name="{name}"'
                assert wanted in own, f"{module.name}.{name} on its module's page"
    assert checked > 60


@pytest.mark.parametrize(("name", "model"), MODELS, ids=lambda v: getattr(v, "__name__", v))
def test_every_setting_has_its_words(name: str, model: type[BaseModel]) -> None:
    rows = {c.id for c in CORE_ROWS} | {own_row(available_modules()[n], m) for n, m in MODELS}
    for field, info in model.model_fields.items():
        extra = extra_of(info)
        assert info.title, f"{name}.{field} has no title: use themi.accounts.setting.setting"
        assert extra.get("row", next(iter(rows))) in rows, f"{name}.{field} names no such row"
        for value in extra.get("choices") or {}:
            # the sitter's day ends after it starts, so each with the widest other
            others = {"sitter_until": {"sitter_from": 0}, "sitter_from": {"sitter_until": 24}}.get(
                field, {}
            )
            model(**{field: value, **others})  # every choice offered is one it takes


def test_no_heading_has_just_one_row() -> None:
    """ST2: with every module on. Groups with little to set share a heading."""
    known = available_modules()
    for kind in ("preferences", "household"):
        models = [(cls, getattr(cls, kind)) for cls in known.values() if getattr(cls, kind)]
        rows = {c.id for c in CORE_ROWS} | {own_row(cls, m) for cls, m in models}
        under: dict[str, set[str]] = {}
        for cls, model in models:
            if own_row(cls, model) in places(cls, model, rows).values():
                under.setdefault(heading_of(cls, model).title, set()).add(own_row(cls, model))
        assert {title: on for title, on in under.items() if len(on) < 2} == {}, kind


async def test_where_food_is_kept_is_said_in_a_few_words(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/settings/household")).text
    row = page.split('id="leftovers"', 1)[1].split("</summary>", 1)[0]
    assert '<span class="row-meta">6 places</span>' in row


def test_no_two_personal_settings_share_a_name() -> None:
    """They're inputs of one form (the household's carry their module's name)."""
    names = [
        f for n, m in MODELS if m is available_modules()[n].preferences for f in m.model_fields
    ]
    assert sorted(names) == sorted(set(names))


@pytest.mark.usefixtures(*CONNECTORS)
async def test_household_settings_are_saved_by_module(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await sign_in(scenario, site, "Erin")
    form = form_of((await site.get("/settings/household")).text)
    form["spending.takeout_budget_cents"] = "250.50"
    if "children_baby.allergies" in form:
        form["children_baby.allergies"] = "Peanuts"
    done = await site.post("/settings/household", data=form)
    assert done.status_code == 303 and done.headers["location"] == "/settings/household"
    store = scenario.app.store
    assert store.household(SpendingSettings).takeout_budget_cents == 25050
    assert store.household(BabySettings).allergies == "Peanuts"
    assert store.household(LittleSettings).allergies == ""  # the same name, another module's


async def test_a_refused_save_keeps_whats_typed_and_changes_nothing(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await sign_in(scenario, site, "Erin")
    form = form_of((await site.get("/settings")).text)
    form |= {"break_extend_minutes": "25", "sprint_work_minutes": "200"}
    page = await site.post("/settings", data=form)
    assert page.status_code == 400 and "Nothing was saved yet" in page.text
    assert 'max="90" value="200"' in page.text and 'max="120" value="25"' in page.text
    row = page.text.split('id="body-double"', 1)[1]
    assert row.lstrip(" >\n").startswith("<details open>")
    erin = scenario.member("Erin")
    assert scenario.app.store.preferences(erin.id, BreaksPreferences).break_extend_minutes == 15


async def test_only_admins_see_the_household_and_server_tabs(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await sign_in(scenario, site, "Husband")
    mine = (await site.get("/settings")).text
    assert "/settings/household" not in mine and "/modules/" not in mine
    for path in ("/settings/household", "/settings/server"):
        assert (await site.get(path)).status_code == 403
    assert (await site.post("/settings/household", data={"csrf": csrf})).status_code == 403


@pytest.mark.usefixtures("fake_search")
async def test_server_settings_are_on_settings_too(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get("/settings/server?open=web_search")).text
    assert 'name="tavily_api_key"' in page and 'id="web_search"' in page
    done = await site.post(
        "/modules/web_search/settings",
        data={"csrf": csrf, "back": "settings", "tavily_api_key": "tvly-secret-9"},
    )
    assert done.headers["location"] == "/settings/server?open=web_search#web_search"
    assert "tvly-secret-9" not in (await site.get("/settings/server")).text


async def test_a_modules_page_has_what_its_model_cant_describe(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    """The body double's mode for each kind of job was only on Settings."""
    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get("/modules/body_double")).text
    assert 'name="job_mode_chores"' in page and 'href="/settings?open=body-double#' in page
    await site.post(
        "/modules/body_double/preferences",
        data={"csrf": csrf, "sprint_work_minutes": "30", "job_mode_chores": "silent"},
    )
    page = (await site.get("/settings")).text
    chores = page.split('name="job_mode_chores"', 1)[1].split("</select>", 1)[0]
    assert re.search(r'value="silent" +selected', chores)
