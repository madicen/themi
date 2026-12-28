"""TP5: choosing what Themi is for: the cards, with Private and without."""

from __future__ import annotations

from tests.scenarios.harness import Scenario
from tests.scenarios.test_modules_editing import admin, draft
from themi.accounts.passkeys import Passkeys
from themi.config import parse_config
from themi.web.welcome import steps

PAGE = "/modules/templates"


def new_themi(scenario: Scenario) -> None:
    scenario.app.services.instance_config = parse_config(
        {"template": "empty", "modules": ["+web_chat"]}
    )


async def test_each_template_has_a_card(scenario: Scenario) -> None:
    async with admin(scenario) as (site, _):
        assert PAGE in (await site.get("/modules")).text
        page = (await site.get(PAGE)).text
        private = (await site.get(f"{PAGE}?private=1")).text
    assert "Needs Telegram and a Google account" in page
    assert "In use" in page.split('id="template-family"')[1].split("</li>")[0]
    assert "goes without" not in page and "With Private, goes without" in private
    assert "Little of it is left" in private.split('id="template-work"')[1].split("</li>")[0]


async def test_a_new_themi_chooses_a_template_with_private(scenario: Scenario) -> None:
    new_themi(scenario)
    Passkeys(scenario.app.store).new_recovery_code(scenario.family.erin)
    words = {"family": "People"}
    step = next(s for s in steps(scenario.app, scenario.family.erin, words) if s.key == "template")
    assert step.href == PAGE and not step.done
    choice = {"template": "family", "private": "1"}
    async with admin(scenario) as (site, csrf):
        ask = (await site.post("/modules/template", data={"csrf": csrf, **choice})).text
        assert "Change to the family template, with Private?" in ask
        assert "Private keeps these of its modules off" in ask and draft(scenario) is None
        done = await site.post("/modules/template", data={"csrf": csrf, **choice, "confirmed": "1"})
        assert done.headers["location"] == "/modules/private"
        assert "Private is the next step" in (await site.get("/modules/private")).text
        scenario.models["qwen3:8b"].queue_text("OK")
        added = await site.post(
            "/modules/private/server",
            data={"csrf": csrf, "kind": "ollama", "base_url": "", "model": "qwen3:8b"},
        )
        assert added.status_code == 303
        scenario.primary.queue_text("OK")
        await site.post("/modules/private", data={"csrf": csrf, "to": "on"})
    saved = draft(scenario)
    assert saved is not None and saved.template == "family" and saved.private is True
    assert saved.modules.get("web_chat") is True


async def test_private_with_the_template_in_use_goes_to_its_page(scenario: Scenario) -> None:
    async with admin(scenario) as (site, csrf):
        response = await site.post(
            "/modules/template", data={"csrf": csrf, "template": "family", "private": "1"}
        )
    assert response.headers["location"] == "/modules/private" and draft(scenario) is None
