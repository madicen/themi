"""MP9: More and Settings show each icon in its module's group's colour, and Themi's own
pages and settings in Themi's."""

from __future__ import annotations

import re

import httpx
import pytest

from tests.fixtures.web import sign_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_golden import CONNECTORS
from themi.modules import icons
from themi.modules.store import Draft, DraftStore
from themi.web.core_rows import CORE_ROWS
from themi.web.setting_rows import SettingsPage
from themi_home.groups import COOKING

TILE = re.compile(r'<span class="tile tint-(\w+)" aria-hidden="true"><svg[^>]*><path d="([^"]+)"')


def entry_tile(page: str, href: str) -> tuple[str, str]:
    """The (colour, drawing) of a page's entry on More."""
    entry = page[page.index(f'<a class="menu-entry" href="{href}"') :]
    found = TILE.search(entry[: entry.index("</a>")])
    assert found, href
    return found[1], found[2]


def row_tile(page: str, row: str) -> tuple[str, str]:
    item = page[page.index(f'<div class="row-item" id="{row}"') :]
    found = TILE.search(item[: item.index("</summary>")])
    assert found, row
    return found[1], found[2]


@pytest.mark.usefixtures(*CONNECTORS)
async def test_more_is_in_the_group_colours(scenario: Scenario, site: httpx.AsyncClient) -> None:
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/more")).text
    assert entry_tile(page, "/recipes")[0] == COOKING.tint
    assert entry_tile(page, "/ai") == ("violet", icons.AI)  # the core's, about the AI group
    assert entry_tile(page, "/family") == ("own", icons.FAMILY)
    assert page.count('<a class="menu-entry"') == len(TILE.findall(page))
    # the bar's icons, and "Your menu bar"'s, stay as they were
    assert 'class="tile' not in page[page.index('id="bar"') :]
    assert 'class="menu-icon"' in page[page.index('id="bar"') :]


@pytest.mark.usefixtures(*CONNECTORS)
async def test_every_settings_row_has_its_modules_icon(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await sign_in(scenario, site, "Erin")
    for path in ("/settings", "/settings/household", "/settings/server"):
        page = (await site.get(path)).text
        rows = re.findall(r'<div class="row-item" id="([^"]+)"', page)
        assert rows, path
        for row in rows:
            row_tile(page, row)  # fails by name when there is none
    mine = (await site.get("/settings")).text
    assert row_tile(mine, "cooking")[0] == COOKING.tint  # The cook screen
    for core in CORE_ROWS:  # Themi's own, also with a module's setting on them
        assert row_tile(mine, core.id) == ("own", core.icon)


def test_a_shared_row_is_its_own_modules(scenario: Scenario) -> None:
    """Leftovers puts a setting on the day summary's row; it isn't Leftovers' row, whichever
    of them was loaded first."""
    from themi.accounts.preferences import Preferences

    erin = scenario.member("Erin")
    page = SettingsPage(scenario.app, Preferences, erin, CORE_ROWS)
    page.models.reverse()
    (row,) = [
        r
        for g in page.groups({"member": erin, **core_values(scenario)})
        for r in g.rows
        if r.id == "day-summary"
    ]
    assert len(row.modules) > 1
    assert (row.title, row.tint, row.icon) == ("Good-morning message", "gold", icons.SUN)


def core_values(scenario: Scenario) -> dict[str, object]:
    """What the core rows' lines read, as little as they need."""
    from themi.accounts.spoken import PRONOUNS
    from themi.core import pronouns
    from themi.web.site import STRENGTH_LABELS

    return {
        "tracking": [],
        "strengths": STRENGTH_LABELS,
        "pronoun_choices": pronouns.CHOICES,
        "themi_pronouns": pronouns.chosen(scenario.app.store),
        "person_pronouns": PRONOUNS,
    }


async def test_a_row_elsewhere_has_no_icon(scenario: Scenario, site: httpx.AsyncClient) -> None:
    DraftStore(scenario.app.db).save(Draft(), None)
    await sign_in(scenario, site, "Erin")
    # WS20: Usage's meters became a table; Getting ready for trips still has rows
    page = (await site.get("/trips/setup")).text
    assert '<div class="row-item"' in page and 'class="tile' not in page
