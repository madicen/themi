"""TP4: turning Private on and off: what it says first, what it won't do, and what's still
there afterwards."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

import httpx
import pytest

from tests.fakes.wiring import family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import csrf_of, sign_in, web_client
from tests.scenarios.harness import ModelBank, Scenario
from themi import clock
from themi.accounts.passkeys import Passkeys
from themi.app import build_app
from themi.channels.outbox import Priority
from themi.config import parse_config
from themi.modules import StartReport
from themi.modules.portal import Portal
from themi.modules.store import DraftStore
from themi.standard.tasks import TaskBoard
from themi.standard.web_chat import WebChatModule

PAGE = "/modules/private"


@asynccontextmanager
async def admin(scenario: Scenario) -> AsyncIterator[tuple[httpx.AsyncClient, str]]:
    async with web_client(scenario) as client:
        yield client, await sign_in(scenario, client, "Erin")


def private(scenario: Scenario) -> None:
    """As after the restart, for the pages."""
    scenario.app.services.instance_config = parse_config({"core": {"private": True}})


def ready_to_go(scenario: Scenario) -> None:
    Passkeys(scenario.app.store).new_recovery_code(scenario.family.erin)


async def test_the_page_says_what_changes_before_anything_does(scenario: Scenario) -> None:
    board = scenario.app.services.get(TaskBoard)
    await board.create(scenario.family.husband, "Take thyroid pill", "text", 1)
    async with admin(scenario) as (site, _):
        assert PAGE in (await site.get("/modules")).text
        page = (await site.get(PAGE)).text
    # AP8b: reminders can ring, for whoever turns notifications on
    assert "A phone rings only where someone has turned notifications on" in page
    assert "medicine reminders and " in page and "turned them on yet" in page
    assert scenario.family.husband.name in page.split("aren't on the website", 1)[-1]
    assert "It contacts Telegram" in page and "It contacts Safeway&#39;s website" in page
    assert "without a cookbook kept in Google Docs" in page
    assert "Turned on with it: Website chat" in page
    assert DraftStore(scenario.app.db).get() is None


async def test_it_wont_lock_the_admin_out(scenario: Scenario) -> None:
    async with admin(scenario) as (site, csrf):
        refused = await site.post(PAGE, data={"csrf": csrf, "to": "on"})
    assert refused.status_code == 400 and "Add a passkey or a recovery code first" in refused.text
    assert DraftStore(scenario.app.db).get() is None


async def test_it_wont_leave_themi_unable_to_answer(scenario: Scenario) -> None:
    ready_to_go(scenario)
    for model in (scenario.primary, scenario.fallback):
        model.fail(20, status=503)
    async with admin(scenario) as (site, csrf):
        refused = await site.post(PAGE, data={"csrf": csrf, "to": "on"})
    assert refused.status_code == 400 and "needs an AI at home that answers" in refused.text


async def test_turning_it_on_waits_for_a_restart_and_can_be_undone(scenario: Scenario) -> None:
    ready_to_go(scenario)
    scenario.primary.queue_text("OK")
    portal = scenario.app.services.get(Portal)
    async with admin(scenario) as (site, csrf):
        done = await site.post(PAGE, data={"csrf": csrf, "to": "on"})
        assert done.status_code == 303
        page = (await site.get("/modules")).text
        assert "turned Private on" in page and "Private on" in page
        assert "Private is on from the next restart" in (await site.get(PAGE)).text
        made = portal.planner().as_config()
        assert made.private and "web_chat" in made.added
        assert "telegram" not in made.removed  # held, not forgotten
        assert "telegram" not in portal.planner().desired()
        await site.post("/modules/undo-last", data={"csrf": csrf})
    assert DraftStore(scenario.app.db).get() is None


async def test_it_asks_for_a_recent_sign_in(scenario: Scenario) -> None:
    ready_to_go(scenario)
    async with admin(scenario) as (site, csrf):
        clock.advance(timedelta(hours=3))
        await site.post(PAGE, data={"csrf": csrf, "to": "on"})
    assert DraftStore(scenario.app.db).get() is None


async def test_an_ai_at_home_is_tried_then_kept(scenario: Scenario) -> None:
    ai, erin = scenario.app.ai_settings, scenario.family.erin
    before = len(ai.backends(erin.id))
    form = {"kind": "ollama", "model": "qwen"}
    async with admin(scenario) as (site, csrf):
        form["csrf"] = csrf
        outside = await site.post(
            f"{PAGE}/server", data={**form, "base_url": "http://203.0.113.7/v1"}
        )
        assert outside.status_code == 400 and "isn&#39;t at home" in outside.text
        scenario.models["qwen"].fail(20, status=503)
        silent = await site.post(f"{PAGE}/server", data=form)
        assert silent.status_code == 400 and "didn&#39;t answer" in silent.text
        assert len(ai.backends(erin.id)) == before
        scenario.models["good"].queue_text("OK")
        kept = await site.post(f"{PAGE}/server", data={**form, "model": "good"})
        assert kept.status_code == 303
        assert "At home (good)" in (await site.get(PAGE)).text


async def test_a_module_it_keeps_off_says_so_and_has_no_switch(scenario: Scenario) -> None:
    private(scenario)
    async with admin(scenario) as (site, csrf):
        page = (await site.get("/modules/weather")).text
        assert "Private keeps this off" in page and "Open-Meteo" in page
        assert '<button class="primary">Turn on</button>' not in page
        tried = await site.post("/modules/weather/switch", data={"csrf": csrf, "to": "on"})
        assert tried.status_code == 303
        assert "Private keeps Weather off" in (await site.get("/modules/weather")).text
        browse = (await site.get("/modules/browse")).text
        assert 'id="module-weather"' not in browse  # not offered as ready
        assert (await site.get("/modules/group/email?to=on")).status_code == 303
        assert (
            "nothing else to turn on while Private is on"
            in (await site.get("/modules/group/email")).text
        )
    assert DraftStore(scenario.app.db).get() is None


async def test_turning_it_off_turns_on_only_whats_ticked(scenario: Scenario) -> None:
    private(scenario)
    portal = scenario.app.services.get(Portal)
    async with admin(scenario) as (site, csrf):
        page = (await site.get(PAGE)).text
        assert 'name="on_telegram"' in page and "Nothing else comes on unless you tick it" in page
        await site.post(PAGE, data={"csrf": csrf, "to": "off", "on_telegram": "1"})
        made = portal.planner().as_config()
    assert not made.private and "telegram" not in made.removed
    assert {"gmail", "claude", "spotify"} <= set(made.removed)
    assert "tasks" not in made.removed


async def test_only_an_admin_may(scenario: Scenario) -> None:
    async with web_client(scenario) as site:
        await sign_in(scenario, site, scenario.family.husband.name)
        assert (await site.get(PAGE)).status_code in (303, 403)


async def test_what_waited_for_telegram_goes_to_the_website(
    scenario: Scenario, family: SeededFamily
) -> None:
    """A reminder queued before the restart reaches the chat once they're there, once."""
    husband = family.husband
    before = scenario.app.outbox
    await before.send(husband, "Take the thyroid pill", kind="task_reminder",
                      priority=Priority.NORMAL,
                      not_before=clock.now() + timedelta(minutes=5))  # fmt: skip
    app = build_app(
        family.db, family.store.cipher, None, provider_factory=ModelBank(),
        modules=[*(m for m in family_modules() if m.name == "tasks"), WebChatModule()],
        report=StartReport(private=True),
    )  # fmt: skip
    clock.advance(timedelta(minutes=10))
    await app.outbox.flush()
    status = "SELECT status FROM outbox WHERE text = 'Take the thyroid pill'"
    assert family.db.scalar(status) == "queued"  # kept: he isn't there yet
    from types import SimpleNamespace

    private_house = SimpleNamespace(app=app, member=app.store.member_by_name)
    async with web_client(private_house) as site:  # type: ignore[arg-type]
        page = await sign_in(private_house, site, husband.name)  # type: ignore[arg-type]
        assert page
        await site.get("/chat")
        clock.advance(timedelta(minutes=30))
        await app.outbox.flush()
        await app.outbox.flush()
        chat = (await site.get("/chat")).text
    assert chat.count("<p>Take the thyroid pill</p>") == 1
    assert csrf_of(chat)


@pytest.mark.parametrize("path", ["/modules", "/modules/browse", "/modules/group/cooking"])
async def test_the_modules_pages_still_open_with_private_on(scenario: Scenario, path: str) -> None:
    private(scenario)
    async with admin(scenario) as (site, _):
        assert (await site.get(path)).status_code == 200
