"""WS8: My AI: services as cards with their status and the key's last letters only, "Test it"
timed (fakes, no network), a banner for jobs with nothing set that fixes them in one press,
and the jobs as a table under their headings."""

from __future__ import annotations

import logging
import re

import httpx
import pytest

from tests.fixtures.web import flash, sign_in
from tests.scenarios.harness import Scenario
from themi.ai.settings import AITask, RouteEntry
from themi.storage.secrets import Secret

KEY = "sk-ant-VeryDistinctiveTestKeyQ7x9"


def unset(scenario: Scenario, *tasks: AITask) -> None:
    """A job with nothing set: a chain can't be saved empty, but one can end up so (its only
    service removed)."""
    for task in tasks:
        scenario.app.db.execute(
            "DELETE FROM ai_routes WHERE member_id = ? AND task = ?",
            (scenario.member("Erin").id, task.value),
        )


def card(page: str, backend_id: int) -> str:
    start = page.index(f'id="backend-{backend_id}"')
    return page[start : page.index("</article>", start)]


async def test_test_it_says_how_fast_it_answered_or_that_it_didnt(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    erin = scenario.member("Erin")
    primary = next(b for b in scenario.app.ai_settings.backends(erin.id) if b.label == "Primary")
    page = (await site.get("/ai")).text
    assert '<span class="chip">Not tested yet</span>' in card(page, primary.id)
    scenario.primary.take(2.4).queue_text("OK")
    response = await site.post(
        f"/ai/backends/{primary.id}/test", headers={"HX-Request": "true", "X-CSRF-Token": csrf}
    )
    assert "Primary answered in 2.4 s (primary)." in response.text
    page = (await site.get("/ai")).text
    assert '<span class="chip good">Working</span>' in card(page, primary.id)
    assert "Answered in 2.4 s." in card(page, primary.id)

    scenario.primary.fail(1, status=403)
    failed = await site.post(f"/ai/backends/{primary.id}/test", data={"csrf": csrf})
    assert failed.headers["location"] == f"/ai#backend-{primary.id}"
    page = await flash(site, failed.headers["location"])
    assert "Primary didn&#39;t answer" in page
    assert '<span class="chip warn">Not reachable</span>' in card(page, primary.id)


async def test_someone_elses_service_cant_be_tested(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    husband = scenario.member("Husband")
    his = scenario.app.ai_settings.backends(husband.id)[0]
    csrf = await sign_in(scenario, site, "Erin")
    response = await site.post(f"/ai/backends/{his.id}/test", data={"csrf": csrf})
    assert "isn&#39;t one of your services" in await flash(site, response.headers["location"])


async def test_a_key_shows_only_its_last_letters_and_isnt_logged(
    scenario: Scenario, site: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    erin = scenario.member("Erin")
    added = scenario.app.ai_settings.add_backend(
        erin, erin.id, "My Claude", "anthropic", api_key=Secret(KEY)
    )
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/ai")).text
    assert "Key ending <code>…Q7x9</code>" in card(page, added.id)
    assert KEY not in page and KEY[:-4] not in page and "TestKey" not in page
    assert KEY not in caplog.text and "Q7x9" not in caplog.text


async def test_the_banner_names_unset_jobs_and_fixes_them(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin = scenario.member("Erin")
    ai = scenario.app.ai_settings
    unset(scenario, AITask.RECIPES, AITask.EMAIL_TRIAGE)
    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get("/ai")).text
    banner = page[page.index('<div class="banner warn"') :]
    banner = banner[: banner.index("</form>")]
    assert "2 jobs with nothing set: Email triage, Recipes." in banner
    assert 'action="/ai/fill"' in banner
    response = await site.post("/ai/fill", data={"csrf": csrf})
    assert "Set 2 jobs." in await flash(site, response.headers["location"])
    talk = ai.chain(erin.id, AITask.CONVERSATION)[0].backend_id
    assert ai.chain(erin.id, AITask.RECIPES) == [RouteEntry(talk, None)]
    assert ai.chain(erin.id, AITask.EMAIL_TRIAGE) == [RouteEntry(talk, None)]
    assert 'class="banner warn"' not in (await site.get("/ai")).text


async def test_a_job_that_needs_its_own_model_is_left_for_them(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    """Without a Gemini service, embedding can't be guessed: it's named, not set."""
    erin = scenario.member("Erin")
    ai = scenario.app.ai_settings
    unset(scenario, AITask.EMBEDDING, AITask.RECIPES)
    csrf = await sign_in(scenario, site, "Erin")
    response = await site.post("/ai/fill", data={"csrf": csrf})
    said = await flash(site, response.headers["location"])
    assert "Set 1 job. These need a model of their own, so pick one below: Choosing which" in said
    assert ai.chain(erin.id, AITask.EMBEDDING) == []


async def test_the_jobs_are_a_table_under_their_headings(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/ai")).text
    jobs = page[page.index("<h2>Where each job goes</h2>") : page.index("<h2>Pictures</h2>")]
    heads = re.findall(r"<h3>([^<]+)</h3>\s*<table class=\"ai-jobs\">", jobs)
    assert heads == ["Talking with you", "Reading and sorting", "Keeping you company"]
    assert '<th scope="col">First choice</th><th scope="col">If that fails</th>' in jobs
    reading = jobs[jobs.index("Reading and sorting") : jobs.index("Keeping you company")]
    assert '<th scope="row">Email triage</th>' in reading
    assert '<th scope="row">Conversation</th>' not in reading
    assert "pictures you send a day" in page and ">Change</span>" in page
