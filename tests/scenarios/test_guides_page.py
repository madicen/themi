"""WS18: the Guides page. The guides down the side and the open one beside it; a chart drawn
as a table; the line that was hard to read in the picture marked and named; Ask Themi about
it; Edit; find. The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

import re
from types import SimpleNamespace
from urllib.parse import unquote

import httpx

from tests.fakes.wiring import family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import sign_in, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_web_chat import signed_in
from themi.app import build_app
from themi.core import keys
from themi.standard.guides import Guide, Guides
from themi.standard.web_chat import WebChatModule

PHOTO = b"JPEG: the Instant Pot grain chart on the fridge"
CHART = (
    "Instant Pot grains\n"
    "Grain | Grain to water | High pressure | Natural release\n"
    "Steel cut oats | 1 : 2 | 4 min | 10 min\n"
    "Brown rice | 1 : 1 | 15 min | 5 min\n"
    "Farro | 1 : 2 | 10 min | 10 min"
)


def guides(scenario: Scenario) -> Guides:
    found = scenario.app.services.maybe(keys.guides)
    assert found is not None
    return found


def guide(scenario: Scenario, guide_id: int) -> Guide:
    found = guides(scenario).by_id(guide_id)
    assert found is not None
    return found


def text(page: str) -> str:
    return page.replace("&#39;", "'").replace("&amp;", "&")


async def from_photo(scenario: Scenario, unclear: list[str]) -> tuple[int, str]:
    scenario.primary.queue_tool_call("guide_from_picture", {"name": "Instant Pot grains"})
    scenario.primary.queue_structured({"readable": True, "text": CHART, "unclear": unclear})
    said = await scenario.picture(
        "Erin", PHOTO, caption="Save this as our Instant Pot grains guide"
    )
    return scenario.app.db.scalar("SELECT id FROM guides"), "\n".join(said)


async def test_a_chart_is_a_table(scenario: Scenario, site: httpx.AsyncClient) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    await site.post("/guides", data={"csrf": csrf, "name": "Instant Pot grains", "text": CHART})
    page = (await site.get("/guides")).text
    table = page[page.index('<table class="guide-chart">') : page.index("</table>")]
    assert '<th scope="col">Grain to water</th>' in table
    assert '<th scope="row">Farro</th><td>1 : 2</td><td>10 min</td><td>10 min</td>' in table
    assert table.count("<tr") == 4  # the head and three grains
    assert '<p class="guide-line">Instant Pot grains</p>' in page  # the heading stays a line
    assert "<pre" not in page


async def test_a_guide_without_cells_stays_lines(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    await site.post(
        "/guides",
        data={"csrf": csrf, "name": "Bedtime", "text": "Bath\nTwo books | the song\nLights out"},
    )
    page = (await site.get("/guides")).text
    assert "<table" not in page  # one line with a | is no chart
    assert '<p class="guide-line">Two books | the song</p>' in page


async def test_the_hard_line_is_shown(scenario: Scenario, site: httpx.AsyncClient) -> None:
    guide_id, said = await from_photo(
        scenario, ["Farro | 1 : 2 | 10 min | 10 min", "not a line of it"]
    )
    assert "“Farro | 1 : 2 | 10 min | 10 min” was hard to read" in said
    assert guide(scenario, guide_id).unclear == ("Farro | 1 : 2 | 10 min | 10 min",)

    await sign_in(scenario, site, "Erin")
    page = text((await site.get("/guides")).text)
    assert re.search(r'<tr class="hard"[^>]*><th scope="row">Farro</th>', page)
    assert page.count('class="hard"') == 1
    assert "Worth a look if a line seems off: “Farro | 1 : 2 | 10 min | 10 min” was hard" in page
    assert "not a line of it" not in page

    # Edited by hand, it's taken as checked.
    csrf = await sign_in(scenario, site, "Erin")
    fixed = CHART.replace("Farro | 1 : 2", "Farro | 1 : 2.5")
    response = await site.post(
        f"/guides/{guide_id}/edit",
        data={"csrf": csrf, "name": "Instant Pot grains", "text": fixed},
    )
    assert response.headers["location"].startswith(f"/guides?open={guide_id}")
    page = text((await site.get(f"/guides?open={guide_id}")).text)
    assert "<td>1 : 2.5</td>" in page and "hard to read" not in page


async def test_ask_opens_chat_about_that_guide(family: SeededFamily) -> None:
    modules = [m for m in family_modules() if m.name != "telegram"] + [WebChatModule()]
    app = build_app(family.db, family.store.cipher, None, modules=modules)
    async with web_client(SimpleNamespace(app=app)) as site:  # type: ignore[arg-type]
        csrf = await signed_in(site, app, family.erin)
        await site.post("/guides", data={"csrf": csrf, "name": "Instant Pot grains", "text": CHART})
        await site.post("/guides", data={"csrf": csrf, "name": "Allie's bedtime", "text": "Bath"})
        grains = family.db.scalar("SELECT id FROM guides WHERE name = 'Instant Pot grains'")
        page = (await site.get(f"/guides?open={grains}")).text
        href = re.search(r'<a class="button" href="([^"]+)">Ask Themi about it</a>', page)
        assert href is not None
        assert unquote(href.group(1)) == "/chat?say=About the “Instant Pot grains” guide: #say"
        chat = text((await site.get(href.group(1).replace("&amp;", "&"))).text)
        assert ">About the “Instant Pot grains” guide: </textarea>" in chat


async def test_without_the_websites_chat_it_says_what_to_ask(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    await site.post("/guides", data={"csrf": csrf, "name": "Instant Pot grains", "text": CHART})
    page = text((await site.get("/guides")).text)
    assert "Ask Themi about it</a>" not in page
    assert "Ask Themi about it in chat, naming it: “in our Instant Pot grains guide, …”" in page


async def test_the_side_and_the_open_one(scenario: Scenario, site: httpx.AsyncClient) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    await site.post("/guides", data={"csrf": csrf, "name": "Instant Pot grains", "text": CHART})
    await site.post(
        "/guides",
        data={"csrf": csrf, "name": "Sourdough starter", "text": "Feed it daily", "personal": "on"},
    )
    starter = scenario.app.db.scalar("SELECT id FROM guides WHERE name = 'Sourdough starter'")
    page = text((await site.get(f"/guides?open={starter}")).text)
    side = page[page.index('aria-label="Your guides"') :]
    side = side[: side.index("</nav>")]
    assert "Instant Pot grains" in side and "Just yours · Feed it daily" in side
    assert f'href="/guides?open={starter}#guide-{starter}" data-find-item aria-current="true"' in (
        side
    )
    opened = page[page.index(f'id="guide-{starter}"') :]
    assert "<h2>Sourdough starter</h2>" in opened and "Grain to water" not in opened
    assert "lists-page guides-page chosen" in page  # on a phone, the open one alone

    # Edit: the form in place; a name another guide has is refused, the rest kept.
    edit = text((await site.get(f"/guides?open={starter}&edit=1")).text)
    assert f'action="/guides/{starter}/edit"' in edit and ">Feed it daily</textarea>" in edit
    response = await site.post(
        f"/guides/{starter}/edit",
        data={"csrf": csrf, "name": "instant pot grains", "text": "Feed it twice"},
    )
    assert "edit=1" in response.headers["location"]
    assert guide(scenario, starter).text == "Feed it daily"
    await site.post(
        f"/guides/{starter}/edit",
        data={"csrf": csrf, "name": "Starter care", "text": "Feed it twice"},
    )
    renamed = guide(scenario, starter)
    assert renamed.name == "Starter care" and renamed.text == "Feed it twice"
    assert renamed.personal  # still just hers

    # Not his to change.
    site.cookies.clear()
    his = await sign_in(scenario, site, "Husband")
    await site.post(f"/guides/{starter}/edit", data={"csrf": his, "name": "X", "text": "Y"})
    assert guide(scenario, starter).name == "Starter care"


async def test_find_a_guide(scenario: Scenario, site: httpx.AsyncClient) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    for name, body in [
        ("Instant Pot grains", CHART),
        ("Sourdough starter", "Feed it daily"),
        ("Allie's bedtime", "Bath, two books"),
        ("Weights", "1 cup flour = 120 g"),
    ]:
        await site.post("/guides", data={"csrf": csrf, "name": name, "text": body})
    page = text((await site.get("/guides")).text)
    assert 'Find a guide <input type="search" id="page-find"' in page
    assert 'data-find="q"' in page and "find.js" in page
    # Each guide's own text goes with its name, so find matches what's in it ("farro").
    card = page[
        page.index(">Instant Pot grains</span>") : page.index(
            "</a>", page.index(">Instant Pot grains</span>")
        )
    ]
    assert '<span class="find-words" hidden>' in card and "Farro" in card
