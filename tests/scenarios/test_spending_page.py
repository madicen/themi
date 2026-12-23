"""WS15: Spending a month at a time, with takeout against its budget and your work total as
tiles, "For work" ticked on your own rows, a filter, missing receipts as a banner and the CSV;
Takeout with what's left on top and each favourite saying whether it fits. The clock starts on
Wednesday 21 October 2026 (Los Angeles); the household's takeout budget is $200."""

from __future__ import annotations

from datetime import date

import httpx

from tests.fixtures.web import sign_in, undo_of
from tests.scenarios.harness import Scenario
from themi_home import keys
from themi_home.spending import Spending
from themi_home.takeout import Takeout

STORE = "https://www.doordash.com/store/1"


def spending(scenario: Scenario) -> Spending:
    return scenario.app.services.get(keys.spending)


def takeout(scenario: Scenario) -> Takeout:
    return scenario.app.services.get(keys.takeout)


def text(page: str) -> str:
    return page.replace("&#39;", "'")


def row_of(page: str, spend_id: int) -> str:
    start = page.index(f'id="spend-{spend_id}"')
    return page[start : page.index("</tr>", start)]


async def test_the_month_switch(scenario: Scenario, site: httpx.AsyncClient) -> None:
    erin = scenario.member("Erin")
    spending(scenario).log(erin, 30_00, "Zareen's", "takeout", on=date(2026, 9, 12))
    spending(scenario).log(erin, 25_00, "Souvla", "takeout", on=date(2026, 10, 2))
    await sign_in(scenario, site, "Erin")
    now = text((await site.get("/spending")).text)
    assert '<a aria-current="true">October 2026</a>' in now
    assert 'href="/spending?month=2026-09&amp;show=all"' in now and "2026-11" not in now
    assert "Souvla" in now and "Zareen" not in now
    before = text((await site.get("/spending?month=2026-09")).text)
    assert '<a aria-current="true">September 2026</a>' in before
    assert "Zareen's" in before and "Souvla" not in before
    assert 'href="/spending?month=2026-10&amp;show=all"' in before


async def test_the_takeout_tile_against_its_budget(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin = scenario.member("Erin")
    spending(scenario).log(erin, 50_00, "Souvla", "takeout")
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/spending")).text
    tile = page[page.index('id="takeout-tile"') :][:900]
    assert "$50.00" in tile and "of $200.00: $150.00 left" in tile
    assert 'max="100" value="25"' in tile  # a <progress>: the site allows no inline styles


async def test_for_work_on_yours_and_not_on_anothers(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    mine = spending(scenario).log(erin, 42_10, "Merit", "eating_out")
    his = spending(scenario).log(husband, 60_00, "Nopa", "eating_out")
    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get("/spending")).text
    assert f'action="/spending/{mine.id}/business"' in row_of(page, mine.id)
    assert "/business" not in row_of(page, his.id)
    ticked = await site.post(f"/spending/{mine.id}/business",
                             data={"csrf": csrf, "on": "1", "month": "2026-10"})  # fmt: skip
    assert spending(scenario).get(mine.id).business
    page = text((await site.get(ticked.headers["location"])).text)
    assert "Merit is for work." in page
    action, fields = undo_of(page)
    await site.post(action, data={"csrf": csrf, **fields})
    assert not spending(scenario).get(mine.id).business
    await site.post(f"/spending/{his.id}/business", data={"csrf": csrf, "on": "1"})
    assert not spending(scenario).get(his.id).business  # only your own


async def test_the_filter(scenario: Scenario, site: httpx.AsyncClient) -> None:
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    food = spending(scenario).log(husband, 30_00, "Souvla", "takeout")
    work = spending(scenario).log(erin, 42_10, "Merit", "eating_out", business=True)
    mine = spending(scenario).log(erin, 18_00, "Tartine", "eating_out")
    await sign_in(scenario, site, "Erin")

    async def ids(show: str) -> set[int]:
        page = (await site.get(f"/spending?show={show}")).text
        return {s.id for s in (food, work, mine) if f'id="spend-{s.id}"' in page}

    assert await ids("all") == {food.id, work.id, mine.id}
    assert await ids("food") == {food.id, mine.id}
    assert await ids("work") == {work.id}
    assert await ids("mine") == {work.id, mine.id}


async def test_a_missing_receipt_banner(scenario: Scenario, site: httpx.AsyncClient) -> None:
    erin = scenario.member("Erin")
    lunch = spending(scenario).log(erin, 42_10, "Merit", "eating_out", business=True)
    csrf = await sign_in(scenario, site, "Erin")
    page = text((await site.get("/spending")).text)
    banner = page[page.index(f'id="receipt-{lunch.id}"') :][:900]
    assert "No receipt yet for Merit, $42.10 on Wed 21 Oct." in banner
    assert "Add it" in banner and f"#entry-{lunch.id}" in banner
    assert f'action="/spending/{lunch.id}/no-receipt"' in banner
    said = await site.post(f"/spending/{lunch.id}/no-receipt",
                           data={"csrf": csrf, "month": "2026-10"})  # fmt: skip
    page = text((await site.get(said.headers["location"])).text)
    assert "Noted: Merit had no receipt." in page
    assert f'id="receipt-{lunch.id}"' not in page
    dinner = spending(scenario).log(erin, 60_00, "Nopa", "eating_out", business=True)
    await sign_in(scenario, site, "Husband")
    assert f'id="receipt-{dinner.id}"' not in (await site.get("/spending")).text  # hers only


async def test_the_csv_on_its_tile(scenario: Scenario, site: httpx.AsyncClient) -> None:
    erin = scenario.member("Erin")
    spending(scenario).log(erin, 42_10, "Merit", "eating_out", business=True)
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/spending")).text
    tile = page[page.index('id="business-tile"') :][:500]
    assert "$42.10" in tile and 'href="/spending/business.csv?month=2026-10"' in tile
    exported = await site.get("/spending/business.csv?month=2026-10")
    assert "Merit,42.10" in exported.text


async def test_a_favourite_that_fits_and_one_that_doesnt(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin = scenario.member("Erin")
    spending(scenario).log(erin, 150_00, "Souvla", "takeout")  # $50 left
    small = takeout(scenario).save_favourite(erin, "Pho", STORE, ["Pho tai", "Spring rolls"], 35_00)
    big = takeout(scenario).save_favourite(erin, "Sushi", STORE, ["Omakase for two"], 80_00)
    await sign_in(scenario, site, "Erin")
    page = text((await site.get("/takeout")).text)
    assert page.index('id="takeout-left"') < page.index(f'id="favourite-{small.id}"')
    assert "<strong>$50.00</strong> left" in page
    pho = page[page.index(f'id="favourite-{small.id}"') :][:1500]
    sushi = page[page.index(f'id="favourite-{big.id}"') :][:1500]
    assert "Fits what's left" in pho and "about $35.00" in pho
    assert "More than what's left" in sushi
    assert "Open on DoorDash" in pho and f'data-copy="#order-{small.id}"' in pho
