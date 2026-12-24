"""WS20: the Usage and Development pages. Usage: four tiles, bars against the limit that turn
amber from 80%, a filter, the limit set in place. Development: Update asks once in place, a
slow reply opens to its steps. Both for admins only. The clock starts Wednesday 21 October
2026, 9 am."""

from __future__ import annotations

import re

import httpx

from tests.fakes.server_runner import FakeRunner
from tests.fixtures.web import flash, sign_in
from tests.scenarios.harness import Scenario

KEY = "gemini.requests"  # 500 a day, from the module


def row_of(page: str, key: str) -> str:
    row = page[page.index(f'<tr id="meter-{key}"') :]
    return row[: row.index("</tr>")]


def tiles(page: str) -> dict[str, tuple[str, str]]:
    found = re.findall(
        r'<span class="g-tile-name">(.*?)</span>\s*<span class="use-big">(.*?)</span>\s*'
        r'<span class="g-tile-line">(.*?)</span>',
        page,
    )
    return {name: (big, line) for name, big, line in found}


async def test_the_four_tiles(scenario: Scenario, site: httpx.AsyncClient) -> None:
    scenario.app.services.usage.count(KEY, 80)
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/admin/usage")).text
    shown = tiles(page)
    assert list(shown) == ["Closest to its limit", "Needs a look", "AI calls", "Busiest day"]
    assert shown["Closest to its limit"] == ("16%", "Gemini, of today&#39;s")
    assert shown["Needs a look"][0] == "0"
    assert shown["AI calls"] == ("80", "today, all AI services")
    assert shown["Busiest day"] == ("Wed 21 Oct", "80 AI calls")


async def test_amber_from_80_and_not_at_79(scenario: Scenario, site: httpx.AsyncClient) -> None:
    usage = scenario.app.services.usage
    usage.count(KEY, 395)  # 79%
    await sign_in(scenario, site, "Erin")
    row = row_of((await site.get("/admin/usage")).text, KEY)
    assert 'class="close"' not in row and "use-bar close" not in row
    assert '<progress class="use-bar" max="100" value="79.0">79%</progress>' in row
    usage.count(KEY, 5)  # 80%
    page = (await site.get("/admin/usage")).text
    row = row_of(page, KEY)
    assert f'<tr id="meter-{KEY}" data-find-item class="close">' in row
    assert '<progress class="use-bar close" max="100" value="80.0">' in row
    assert tiles(page)["Closest to its limit"][0] == "80%"
    assert 'class="g-tile warn"' in page

    # Getting close shows only that one; Needs a look, none.
    close = (await site.get("/admin/usage?show=close")).text
    assert close.count("<tr id=") == 1 and f'id="meter-{KEY}"' in close
    look = (await site.get("/admin/usage?show=look")).text
    assert "<tr id=" not in look and "Every limit was checked lately." in look


async def test_a_limit_set_in_place(scenario: Scenario, site: httpx.AsyncClient) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    row = row_of((await site.get("/admin/usage")).text, KEY)
    assert re.search(r"<summary[^>]*>500 a day</summary>", row)
    assert f'action="/admin/usage/{KEY}/limit"' in row  # the form is in the row itself
    response = await site.post(f"/admin/usage/{KEY}/limit", data={"csrf": csrf, "per_day": "100"})
    assert response.headers["location"] == f"/admin/usage#meter-{KEY}"
    row = row_of(await flash(site, "/admin/usage"), KEY)
    assert re.search(r"<summary[^>]*>100 a day</summary>", row) and "Household's limit" in row


async def test_slow_background_jobs_fold_away(scenario: Scenario, site: httpx.AsyncClient) -> None:
    from themi.scheduler import JobTime

    await sign_in(scenario, site, "Erin")
    assert scenario.app.scheduler is not None
    scenario.app.scheduler.times["gmail.poll"] = JobTime("gmail.poll", runs=4, last=2, longest=75)
    page = (await site.get("/admin/usage")).text
    assert '<details class="fold slow-jobs-fold">' in page
    assert '<summary>Slowest background jobs <span class="count">1</span></summary>' in page


async def test_update_asks_once_in_place(
    scenario: Scenario, fake_runner: FakeRunner, site: httpx.AsyncClient
) -> None:
    fake_runner.install(newest="1.5.0")
    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get("/dev")).text
    assert '<button class="primary" name="ask" value="1">Update to 1.5.0</button>' in page
    assert "1.5.0 is out" in page and "<details>\n    <summary>Update" not in page
    asked = await site.post("/dev/server/update", data={"csrf": csrf, "ask": "1"})
    assert asked.headers["location"] == "/dev?ask=update#ask"
    assert fake_runner.request() is None  # only asked, so far
    page = (await site.get(asked.headers["location"])).text
    ask = page[page.index('class="ask-in-place"') :]
    assert "Update to 1.5.0? Themi stops for a minute or two." in ask
    assert "Yes, update now</button>" in ask and 'name="ask"' not in ask[: ask.index("</form>")]
    await site.post("/dev/server/update", data={"csrf": csrf})
    assert fake_runner.request() is not None


async def test_a_slow_reply_opens_to_its_steps(scenario: Scenario, site: httpx.AsyncClient) -> None:
    scenario.primary.take(16).queue_tool_call("list_open_items", {})
    scenario.primary.take(18).queue_text("Nothing open.")
    await scenario.say("Erin", "What's open?")
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/dev")).text
    reply = page[page.index('<details class="slow-reply"') :]
    reply = reply[: reply.index("</details>")]
    summary = reply[: reply.index("</summary>")]
    assert "34.0 s · Erin" in summary and 'class="split-bar"' in summary
    assert '<rect class="part-model" x="0" y="0" width="100.0"' in summary  # two model calls
    steps = reply[reply.index('<ol class="slow-steps">') :]
    assert "Model: 16.0 s (Primary)" in steps and "Tool list_open_items: 0.0 s" in steps
    # the medians as tiles; tools and thumbs-downs as two short cards
    assert (
        '<span class="g-tile-name"><span class="swatch part-model"></span>The model</span>' in page
    )
    assert '<div class="two-up dev-cards">' in page and "<h2>Marked wrong</h2>" in page


async def test_admins_only(scenario: Scenario, site: httpx.AsyncClient) -> None:
    csrf = await sign_in(scenario, site, "Husband")
    for path in ("/admin/usage", "/dev", "/dev?ask=update"):
        response = await site.get(path)
        assert response.status_code == 403, path
    asked = await site.post("/dev/server/update", data={"csrf": csrf, "ask": "1"})
    assert asked.status_code == 403
