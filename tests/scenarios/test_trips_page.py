"""WS17: the Trips page. The next trip is a banner saying when getting ready starts; house jobs
are columns by day before leaving; packing is each person's list side by side; the pet sitter
tab says whether each supply lasts, with Add it to groceries. The clock starts on Wednesday
21 October 2026 (Los Angeles)."""

from __future__ import annotations

import re
from datetime import date

import httpx

from tests.fixtures.web import sign_in
from tests.scenarios.harness import Scenario
from themi.core import keys as core_keys
from themi_home import keys
from themi_home.supplies import Supply
from themi_home.trips import Trips, TripsSettings

PAGE = "/trips/setup"


def trips(scenario: Scenario) -> Trips:
    return scenario.app.services.get(core_keys.trips)


def text(page: str) -> str:
    return re.sub(r"\s+", " ", page.replace("&#39;", "'"))


def plan_trip(scenario: Scenario, *going: str) -> None:
    people = [scenario.member(n) for n in going or ("Erin", "Husband")]
    trips(scenario).make(scenario.member("Erin"), date(2026, 11, 6), date(2026, 11, 9), people,
                         destination="Tahoe")  # fmt: skip


async def test_no_trip(scenario: Scenario, site: httpx.AsyncClient) -> None:
    await sign_in(scenario, site, "Erin")
    page = text((await site.get(PAGE)).text)
    assert 'id="no-trip"' in page and 'id="next-trip"' not in page


async def test_one_trip_is_a_banner_with_when_getting_ready_starts(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    plan_trip(scenario)
    ready = scenario.app.store.household(TripsSettings).ready_days
    await sign_in(scenario, site, "Erin")
    page = text((await site.get(PAGE)).text)
    banner = page[page.index('id="next-trip"') :][:500]
    assert "leaving" in banner and "Getting ready starts" in banner
    assert "Erin and Husband going" in banner
    assert ready > 0


async def test_the_jobs_by_day(scenario: Scenario, site: httpx.AsyncClient) -> None:
    await sign_in(scenario, site, "Erin")
    page = (await site.get(PAGE)).text
    jobs = page[page.index('id="tab-jobs"') : page.index('id="tab-packing"')]
    columns = re.findall(r'<div class="day-column" id="day-(\d+)">\s*<h3>([^<]+)</h3>', jobs)
    assert columns, "no day columns"
    days = [int(d) for d, _ in columns]
    assert days == sorted(days, reverse=True)  # furthest from leaving first
    assert ("1", "The day before") in columns or ("0", "Leaving day") in columns
    assert 'class="chip' in jobs  # who, and any condition, on each card


async def test_packing_per_person_side_by_side(scenario: Scenario, site: httpx.AsyncClient) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    await site.post(f"{PAGE}/packing", data={"csrf": csrf, "what": "Sunglasses", "who": "each"})
    await site.post(f"{PAGE}/packing", data={"csrf": csrf, "what": "Laptop", "who": "erin"})
    plan_trip(scenario)
    page = text((await site.get(f"{PAGE}?tab=packing")).text)
    assert '<div class="tab-panel" id="tab-packing">' in page
    packers = page[page.index('class="day-columns packers"') : page.index("The packing list")]
    erin = packers[packers.index("<h3>Erin</h3>") : packers.index("<h3>Husband</h3>")]
    husband = packers[packers.index("<h3>Husband</h3>") :]
    assert "Sunglasses" in erin and "Laptop" in erin
    assert "Sunglasses" in husband and "Laptop" not in husband


async def test_will_it_last_adds_to_groceries(scenario: Scenario, site: httpx.AsyncClient) -> None:
    scenario.app.services.supply_sources.append(
        lambda: [
            Supply("the cat feeder", "food", 10, "%", 5, True),  # two days: won't last
            Supply("the CatGenie", "granules", 90, "cleans", 3, True),  # a month: lasts
        ]
    )
    plan_trip(scenario)
    csrf = await sign_in(scenario, site, "Erin")
    page = text((await site.get(f"{PAGE}?tab=sitter")).text)
    lasting = page[page.index('id="lasting"') :]
    feeder = lasting[lasting.index("The cat feeder") :][:600]
    genie = lasting[lasting.index("The CatGenie") :][:600]
    assert "Won't last" in feeder and 'value="cat food"' in feeder
    assert "Lasts" in genie and "Add it to groceries" not in genie
    added = await site.post(f"{PAGE}/supplies/groceries", data={"csrf": csrf, "item": "cat food"})
    assert added.headers["location"] == f"{PAGE}?tab=sitter#lasting"
    groceries = scenario.app.services.get(keys.groceries)
    assert groceries.is_needed("cat food") or "cat food" in groceries.awaiting_approval()
