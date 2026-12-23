"""WS9: the Accounts page. A summary line says what's connected, each Google account is a
card with its calendars, expected emails and cookbook inside, a broken link has "Link it again"
right there, and the calendars Themi reads open in place, each on or off in its colour (the
wall's, DC14). The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

import re

import httpx
import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import sign_in, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_module_sections import without
from tests.scenarios.test_triage import ERIN, link
from themi.core.colours import Colours, key_of
from themi.web.accounts_page import summary_line
from themi_google import keys
from themi_home.wall_columns import WallColumns

WORK = "erin.work@example.com"


def text(page: str) -> str:
    return page.replace("&#39;", "'")


def account_id(scenario: Scenario, address: str = ERIN) -> int:
    return int(scenario.app.db.scalar("SELECT id FROM linked_accounts WHERE address = ?",
                                      (address,)))  # fmt: skip


def chosen(scenario: Scenario, address: str = ERIN) -> list[tuple[str, str]]:
    reader = scenario.app.services.maybe(keys.calendars)
    assert reader is not None
    return list(reader.calendars(account_id(scenario, address)))


@pytest.fixture
async def linked(
    scenario: Scenario, fake_google: FakeGoogle, fake_gcal: FakeGcal, site: httpx.AsyncClient
) -> FakeGcal:
    await link(scenario, site, fake_google, "Erin", ERIN)
    return fake_gcal


def test_the_summary_line_names_what_needs_linking() -> None:
    assert summary_line([]) == "Everything's connected."
    assert summary_line(["the fridge"]) == "Everything's connected except the fridge."
    assert summary_line(["the fridge", "the CatGenie", ERIN]) == (
        f"The fridge, the CatGenie and {ERIN} need linking again."
    )
    assert summary_line([ERIN, "the fridge"]) == f"{ERIN} and the fridge need linking again."


async def test_everything_connected_and_each_account_a_card_with_three_tiles(
    scenario: Scenario, linked: FakeGcal, site: httpx.AsyncClient
) -> None:
    await sign_in(scenario, site, "Erin")
    page = text((await site.get("/accounts")).text)
    assert '<p class="page-line">Everything\'s connected.</p>' in page
    card = page[page.index(f'id="account-{account_id(scenario)}"') :]
    assert "Calendars" in card and "Expected emails" in card
    assert "Themi watches this inbox" in card and "Time-sensitive senders" in card
    assert "Link it again" not in card


async def test_a_broken_link_says_so_with_link_it_again_right_there(
    scenario: Scenario, linked: FakeGcal, site: httpx.AsyncClient
) -> None:
    scenario.app.store.set_linked_account_enabled(account_id(scenario), False)
    await sign_in(scenario, site, "Erin")
    page = text((await site.get("/accounts")).text)
    assert f"Everything's connected except {ERIN}." in page
    card = page[page.index(f'id="account-{account_id(scenario)}"') : page.index("</article>")]
    assert "Needs linking again" in card
    assert re.search(r'action="/accounts/link".*?Link it again', card, re.S)


async def test_two_broken_links_are_named_together(
    scenario: Scenario,
    linked: FakeGcal,
    fake_google: FakeGoogle,
    site: httpx.AsyncClient,
) -> None:
    await link(scenario, site, fake_google, "Erin", WORK)
    for address in (ERIN, WORK):
        scenario.app.store.set_linked_account_enabled(account_id(scenario, address), False)
    await sign_in(scenario, site, "Erin")
    page = text((await site.get("/accounts")).text)
    assert f"{ERIN} and {WORK} need linking again." in page


async def test_a_calendar_turned_on_and_off_in_place(
    scenario: Scenario, linked: FakeGcal, site: httpx.AsyncClient
) -> None:
    linked.add_calendar(ERIN, "Work")
    csrf = await sign_in(scenario, site, "Erin")
    aid = account_id(scenario)
    fragment = (await site.get(f"/accounts/{aid}/calendars/inline")).text
    assert "<html" not in fragment  # only the list, for htmx to drop into the tile
    work = re.search(r'name="calendar" value="([^"]+)">\s*<input type="hidden" name="name" '
                     r'value="Work">', fragment)  # fmt: skip
    assert work is not None
    turned = await site.post(f"/accounts/{aid}/calendars/toggle",
                             data={"csrf": csrf, "calendar": work[1], "name": "Work", "on": "1"},
                             headers={"HX-Request": "true"})  # fmt: skip
    assert turned.status_code == 200 and 'aria-checked="true" aria-label="Themi reads Work"' in (
        turned.text
    )
    assert (work[1], "Work") in chosen(scenario)
    form = {"csrf": csrf, "calendar": work[1], "name": "Work", "on": "0"}
    off = await site.post(f"/accounts/{aid}/calendars/toggle", data=form)
    assert off.status_code == 303
    assert (work[1], "Work") not in chosen(scenario)
    page = text((await site.get(off.headers["location"])).text)
    assert "Themi leaves Work alone now." in page


async def test_the_colour_shown_is_the_walls(
    scenario: Scenario, linked: FakeGcal, site: httpx.AsyncClient
) -> None:
    columns = WallColumns(scenario.app.db)
    scenario.app.services.colour_source = columns  # as the Wall module does
    erin = scenario.member("Erin")
    Colours(scenario.app.services).choose(erin, {key_of(erin): "p4"})
    await sign_in(scenario, site, "Erin")
    fragment = (await site.get(f"/accounts/{account_id(scenario)}/calendars/inline")).text
    assert 'class="cal tone-p4"' in fragment
    assert 'href="/family#colours"' in fragment
    page = (await site.get("/accounts")).text
    assert 'class="cal tone-p4"' in page  # the tile's list before it opens, too


async def test_without_the_google_module_the_page_still_says_whats_connected(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_google: FakeGoogle
) -> None:
    async with (
        without(family, fake_telegram, "google", google=fake_google) as scenario,
        web_client(scenario) as site,
    ):
        await sign_in(scenario, site, "Erin")
        page = text((await site.get("/accounts")).text)
        assert "Everything's connected." in page
        assert "g-tile" not in page


@pytest.mark.usefixtures("fake_google")
async def test_nothing_linked_yet_isnt_something_broken(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    """No account linked means no family calendar yet, which isn't one that needs linking
    "again"."""
    await sign_in(scenario, site, "Erin")
    page = text((await site.get("/accounts")).text)
    assert '<p class="page-line">Everything\'s connected.</p>' in page
