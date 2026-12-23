"""WS12: Rules and memory as four tabs with counts. A draft from chat is a banner with Lock it in
and Set it aside, a memory is pinned in one press, find works in the tab, and a place says its
parking and how early in one line (PW's numbers)."""

from __future__ import annotations

import re

import httpx

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.travel import FakeTravel
from tests.fixtures.web import sign_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_journal import PACIFIERS, next_day, talk_about_pacifiers
from tests.scenarios.test_travel import ready as ready
from tests.scenarios.test_walk_in import old_saved_place
from themi.core import keys
from themi.standard.memory import Memory

TABS = ("rules", "memory", "places", "journal")


def memory(scenario: Scenario) -> Memory:
    found = scenario.app.services.maybe(keys.memory)
    assert found is not None
    return found


def text(page: str) -> str:
    return page.replace("&#39;", "'")


def panel(page: str, tab: str) -> str:
    start = page.index(f'<div class="tab-panel" id="tab-{tab}"')
    end = page.find('<div class="tab-panel"', start + 1)
    return page[start : end if end > 0 else page.index("<script>", start)]


def shown(page: str) -> list[str]:
    return [t for t in TABS if f'id="tab-{t}">' in page]


async def test_each_tab_and_its_count(scenario: Scenario, site: httpx.AsyncClient) -> None:
    erin = scenario.member("Erin")
    memory(scenario).remember(erin, "bins", "Bins go out Wednesday mornings.")
    memory(scenario).remember(erin, "milk", "Erin likes oat milk.", scope="member")
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/knowledge")).text
    assert shown(page) == ["rules"]  # the first tab, the others hidden
    assert '<a href="/knowledge?tab=memory">Memory (2)</a>' in page
    assert '<a href="/knowledge?tab=rules" aria-current="true">Rules (0)</a>' in page
    assert "Places (0)" in page and "Journal (0)" in page
    for tab in TABS:
        page = (await site.get(f"/knowledge?tab={tab}")).text
        assert shown(page) == [tab]
    assert shown((await site.get("/knowledge?tab=nonsense")).text) == ["rules"]


async def test_old_anchors_go_to_their_tab(scenario: Scenario, site: httpx.AsyncClient) -> None:
    """Old links (#places, #fact-3) open their tab in the page; a change goes back to its
    tab by name."""
    erin = scenario.member("Erin")
    fact = memory(scenario).remember(erin, "bins", "Bins go out Wednesday mornings.")
    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get("/knowledge")).text
    for anchor, tab in (("rules", "rules"), ("memory", "memory"), ("places", "places"),
                        ("journal", "journal"), (f"fact-{fact.id}", "memory")):  # fmt: skip
        assert f'id="{anchor}"' in panel(page, tab), anchor
    assert 'closest(".tab-panel")' in page  # the script that opens the anchor's tab
    pinned = await site.post(f"/facts/{fact.id}/pin", data={"csrf": csrf})
    assert pinned.headers["location"] == f"/knowledge?tab=memory#fact-{fact.id}"
    added = await site.post("/places/new", data={"csrf": csrf, "name": "", "address": ""})
    assert added.headers["location"] == "/knowledge?tab=places"


async def test_the_draft_banner_and_its_two_actions(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin = scenario.member("Erin")
    rulebook = scenario.app.rulebook
    first = await rulebook.propose(erin, "No calls before 9", "Don't schedule calls before 9 am.")
    second = await rulebook.propose(erin, "Quiet Sundays", "Keep Sundays free of chores.")
    csrf = await sign_in(scenario, site, "Erin")
    page = ""
    for tab in TABS:  # on every tab
        page = text((await site.get(f"/knowledge?tab={tab}")).text)
        assert page.count('class="banner warn"') == 2
    banner = page[page.index(f'id="draft-{first.id}"') :][:900]
    assert "No calls before 9" in banner and "Lock it in" in banner and "Set it aside" in banner
    locked = await site.post(f"/rules/{first.id}/lock", data={"csrf": csrf})
    assert locked.headers["location"] == "/knowledge?tab=rules"
    assert [r.id for r in rulebook.household()] == [first.id]
    await site.post(f"/rules/{second.id}/discard", data={"csrf": csrf})
    assert rulebook.drafts(erin) == []
    page = (await site.get("/knowledge")).text
    assert 'class="banner warn"' not in page and "Rules (1)" in page


async def test_pin_and_unpin_in_one_press(scenario: Scenario, site: httpx.AsyncClient) -> None:
    erin = scenario.member("Erin")
    fact = memory(scenario).remember(erin, "bins", "Bins go out Wednesday mornings.")
    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get("/knowledge?tab=memory")).text
    row = page[page.index(f'id="fact-{fact.id}"') :]
    actions = row[row.index("row-actions") :][:600]  # on the row, without opening it
    assert f'action="/facts/{fact.id}/pin"' in actions and 'aria-pressed="false"' in actions
    await site.post(f"/facts/{fact.id}/pin", data={"csrf": csrf})
    assert memory(scenario).get(fact.id).pinned
    page = (await site.get("/knowledge?tab=memory")).text
    row = page[page.index(f'id="fact-{fact.id}"') :]
    assert f'action="/facts/{fact.id}/unpin"' in row and 'aria-pressed="true"' in row
    await site.post(f"/facts/{fact.id}/unpin", data={"csrf": csrf})
    assert not memory(scenario).get(fact.id).pinned


async def test_find_in_each_tab(scenario: Scenario, site: httpx.AsyncClient) -> None:
    """One find box filters the rows of the tab that's open (find.js reads the groups)."""
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/knowledge")).text
    assert page.count('data-find=""') == 1
    assert "Find in this tab" in page
    for tab in TABS:
        assert "<section data-group>" in panel(page, tab), tab


async def test_the_journal_search_says_what_to_try(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await talk_about_pacifiers(scenario)
    scenario.primary.queue_structured(PACIFIERS)
    await next_day(scenario, hour=9)
    await sign_in(scenario, site, "Erin")
    page = text((await site.get("/knowledge?q=plumber")).text)
    assert shown(page) == ["journal"]  # a search opens the journal
    assert "Nothing in your journal about that. Try a single word, or a name" in page
    page = text((await site.get("/knowledge?tab=journal")).text)
    assert "Try one word from that day" in page and "Journal (1)" in page
    assert '<input type="hidden" name="tab" value="journal">' in page


async def test_a_places_line_says_parking_and_how_early(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel, site: httpx.AsyncClient
) -> None:
    fake_travel.place("200 Smile Way", 37.780, -122.420)
    place_id = old_saved_place(scenario, early=10)
    csrf = await sign_in(scenario, site, "Erin")
    form = {"csrf": csrf, "name": "Smile Dental", "address": "200 Smile Way", "aliases": "",
            "hours": "", "note": "", "arrive_early": "5", "parking_minutes": "8"}  # fmt: skip
    await site.post(f"/places/{place_id}/edit", data=form)
    page = (await site.get("/knowledge?tab=places")).text
    row = page[page.index(f'id="place-{place_id}"') : page.index("</summary>", page.index(
        f'id="place-{place_id}"'))]  # fmt: skip
    line = re.sub(r"\s+", " ", row)
    assert "200 Smile Way · 8 min to park · there 5 min early" in line
