"""WS10: what Themi does alone. Each kind of action is switched on its row, with Undo; what
always asks has a lock; a paused one is a banner at the top with "Make it automatic again"; the
page filters by state and finds."""

from __future__ import annotations

import httpx

from tests.fixtures.web import sign_in, undo_of
from tests.scenarios.harness import Scenario
from themi.autonomy import Tier


def row_of(page: str, name: str) -> str:
    start = page.index(f'id="tier-{name}"')
    end = page.find('<div class="row-item', start + 1)
    return page[start : end if end > 0 else len(page)]


def text(page: str) -> str:
    return page.replace("&#39;", "'")


async def test_a_switch_on_the_row_and_its_undo(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    autonomy = scenario.app.services.autonomy
    page = (await site.get("/tiers")).text
    switch = row_of(page, "grocery_list_add")
    assert 'action="/tiers/grocery_list_add/automatic"' in switch
    assert '<span class="on" aria-current="true">Asks first</span>' in switch
    moved = await site.post("/tiers/grocery_list_add/automatic", data={"csrf": csrf, "show": ""})
    assert moved.headers["location"] == "/tiers#tier-grocery_list_add"
    assert autonomy.category("grocery_list_add").tier is Tier.AUTOMATIC
    page = (await site.get(moved.headers["location"])).text
    assert '<span class="on" aria-current="true">Automatic</span>' in row_of(
        page, "grocery_list_add"
    )
    action, fields = undo_of(page)
    assert action == "/tiers/grocery_list_add/supervised"
    await site.post(action, data={"csrf": csrf, **fields})
    assert autonomy.category("grocery_list_add").tier is Tier.SUPERVISED


async def test_a_switch_keeps_the_filter(scenario: Scenario, site: httpx.AsyncClient) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    moved = await site.post(
        "/tiers/grocery_list_add/automatic", data={"csrf": csrf, "show": "asks"}
    )
    assert moved.headers["location"] == "/tiers?show=asks#tier-grocery_list_add"


async def test_a_locked_one_has_no_switch_and_cant_be_switched(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get("/tiers")).text
    locked = row_of(page, "email_reply")
    assert 'class="tier-lock"' in locked and "tier-switch" not in locked
    await site.post("/tiers/email_reply/automatic", data={"csrf": csrf})
    assert scenario.app.services.autonomy.category("email_reply").tier is Tier.SUPERVISED


async def test_the_filter_and_find(scenario: Scenario, site: httpx.AsyncClient) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    await site.post("/tiers/grocery_list_add/automatic", data={"csrf": csrf})
    automatic = (await site.get("/tiers?show=automatic")).text
    assert 'id="tier-grocery_list_add"' in automatic and 'id="tier-email_reply"' not in automatic
    assert '<a href="/tiers?show=automatic" aria-current="true">Automatic</a>' in automatic
    asks = (await site.get("/tiers?show=asks")).text
    assert 'id="tier-grocery_list_add"' not in asks and 'id="tier-email_reply"' in asks
    paused = text((await site.get("/tiers?show=paused")).text)
    assert "Nothing is paused right now." in paused and 'id="tier-' not in paused
    assert 'data-find=""' in automatic  # the find box, as on Settings
    assert 'id="tier-' in (await site.get("/tiers?show=nonsense")).text  # unknown: all


async def test_a_paused_one_is_a_banner_with_its_button(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    autonomy = scenario.app.services.autonomy
    await site.post("/tiers/email_mark_read/automatic", data={"csrf": csrf})
    autonomy.escalate("email_mark_read", "a bill confirmation is late")
    page = text((await site.get("/tiers")).text)
    banner = page[page.index('class="banner warn"') :][:700]
    assert "is asking first again, because a bill confirmation is late." in banner
    assert 'action="/tiers/email_mark_read/resume"' in banner
    assert "Make it automatic again" in banner
    assert 'id="tier-email_mark_read"' in (await site.get("/tiers?show=paused")).text
    await site.post("/tiers/email_mark_read/resume", data={"csrf": csrf})
    assert not autonomy.category("email_mark_read").escalated
    assert 'class="banner warn"' not in (await site.get("/tiers")).text


async def test_not_an_admin_sees_shared_ones_without_a_switch(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    await site.post("/tiers/grocery_list_add/automatic", data={"csrf": csrf})
    scenario.app.services.autonomy.escalate("grocery_list_add", "it added too much")
    csrf = await sign_in(scenario, site, "Husband")
    page = text((await site.get("/tiers")).text)
    shared = row_of(page, "grocery_list_add")
    assert "tier-switch" not in shared and "An admin can change this one." in shared
    own = row_of(page, "email_archive_noise")  # his own email: still his to switch
    assert "Make automatic for me" in own
    assert "is asking first again" in page and "Make it automatic again" not in page
    await site.post("/tiers/grocery_list_add/supervised", data={"csrf": csrf})
    assert scenario.app.services.autonomy.category("grocery_list_add").tier is Tier.AUTOMATIC
