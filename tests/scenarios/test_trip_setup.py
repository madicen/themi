"""VA11: the readiness list and the pet-sitter checklist set up on the Trips page, a row and
a form an item, never typed as `|` lines. The page writes the same household settings the
trip reads."""

from __future__ import annotations

import html
import re
from importlib import resources

import httpx

from tests.fixtures.web import csrf_of, flash, sign_in
from tests.scenarios.harness import Scenario
from themi_home.trips import TripsSettings

PAGE = "/trips/setup"


def settings(scenario: Scenario) -> TripsSettings:
    return scenario.app.store.household(TripsSettings)


def at(scenario: Scenario, starts: str) -> int:
    """The index of the readiness line that starts with `starts`."""
    lines = settings(scenario).template
    return next(i for i, line in enumerate(lines) if line.startswith(starts))


def text_of(page: str) -> str:
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page)))


async def signed_in(scenario: Scenario, site: httpx.AsyncClient, who: str = "Erin") -> str:
    await sign_in(scenario, site, who)
    return csrf_of((await site.get(PAGE)).text)


async def test_the_lists_show_as_rows_by_day_with_what_each_means(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await sign_in(scenario, site, "Erin")
    assert f'href="{PAGE}"' in (await site.get("/more")).text
    page = text_of((await site.get(PAGE)).text)
    assert "2 days before" in page and "The day before" in page and "Leaving day" in page
    assert "Fill all the feeders" in page and "Only if: nobody's home" in page
    assert "Themi checks" in page and "Ticks itself" in page
    assert "Clothes for [the trip's days] days" in page  # packing, {days} said in words
    assert "Ticks itself from the feeders" in page and "Cover the cage at dusk" in page
    assert " | " not in page  # nothing to read or type as a line


async def test_a_job_edited_added_moved_and_taken_off(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await signed_in(scenario, site)
    feeders = at(scenario, "Fill all the feeders")
    await site.post(
        f"{PAGE}/item/{feeders}",
        data={"csrf": csrf, "what": "Fill all the feeders", "who": "erin", "when": "2",
              "only_if": "sitter", "check_feeders": "on", "check_oven": "on"},
    )  # fmt: skip
    assert "Saved Fill all the feeders." in await flash(site, PAGE)
    assert settings(scenario).template[feeders] == (
        "Fill all the feeders | erin | 2 days before | sitter | feeders, oven"
    )

    await site.post(
        f"{PAGE}/job",
        data={"csrf": csrf, "what": "Water the plants", "who": "either", "when": "0",
              "only_if": "3+ nights"},
    )  # fmt: skip
    assert "Added Water the plants." in await flash(site, PAGE)
    assert settings(scenario).template[-1] == "Water the plants | either | leaving day | 3+ nights"

    dishwasher = at(scenario, "Run the dishwasher")
    await site.post(f"{PAGE}/item/{dishwasher}/move", data={"csrf": csrf, "to": "down"})
    assert "Moved Run the dishwasher." in await flash(site, PAGE)
    leaving = [line.partition(" |")[0] for line in settings(scenario).template
               if "| leaving day" in line]  # fmt: skip
    assert leaving[:2] == ["Take out the trash and recycling", "Run the dishwasher"]

    plants = at(scenario, "Water the plants")
    await site.post(f"{PAGE}/item/{plants}/delete", data={"csrf": csrf})
    assert "Took off Water the plants." in await flash(site, PAGE)
    assert not any(line.startswith("Water") for line in settings(scenario).template)


async def test_a_job_that_cant_be_read_back_isnt_saved(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await signed_in(scenario, site)
    before = settings(scenario).template
    await site.post(f"{PAGE}/job", data={"csrf": csrf, "what": "Feed | the fish", "when": "1"})
    assert "Not saved: an item can&#39;t have a | in it." in await flash(site, PAGE)
    await site.post(f"{PAGE}/job", data={"csrf": csrf, "what": "Run the dishwasher", "when": "1"})
    assert "Not saved:" in await flash(site, PAGE)  # it's on the list already
    await site.post(f"{PAGE}/job", data={"csrf": csrf, "what": "Pack the car", "who": "themi"})
    assert settings(scenario).template[-1] == "Pack the car | Themi | day before"
    assert settings(scenario).template[:-1] == before


async def test_packing_added_and_taken_off(scenario: Scenario, site: httpx.AsyncClient) -> None:
    csrf = await signed_in(scenario, site)
    await site.post(f"{PAGE}/packing", data={"csrf": csrf, "what": "Sunglasses", "who": "each"})
    assert "Added Sunglasses." in await flash(site, PAGE)
    await site.post(f"{PAGE}/packing", data={"csrf": csrf, "what": "Her pillow", "who": "erin"})
    assert settings(scenario).template[-2:] == (
        "Sunglasses | each | packing",
        "Her pillow | erin | packing",
    )
    await site.post(f"{PAGE}/item/{at(scenario, 'Sunglasses')}/delete", data={"csrf": csrf})
    assert "Took off Sunglasses." in await flash(site, PAGE)
    assert "Sunglasses | each | packing" not in settings(scenario).template


async def test_the_sitters_list_by_animal(scenario: Scenario, site: httpx.AsyncClient) -> None:
    csrf = await signed_in(scenario, site)
    await site.post(f"{PAGE}/sitter", data={"csrf": csrf, "animal": "Cat", "what": "Brush her"})
    assert "Added Brush her for the cat." in await flash(site, PAGE)
    await site.post(f"{PAGE}/animal", data={"csrf": csrf, "animal": "Bird", "name": "Parrot"})
    assert "Saved the parrot." in await flash(site, PAGE)
    await site.post(f"{PAGE}/animal", data={"csrf": csrf, "animal": "Dog", "remove": "1"})
    assert "Took the dog off." in await flash(site, PAGE)
    await site.post(f"{PAGE}/sitter", data={"csrf": csrf, "animal": "fish", "what": "A pinch"})
    lines = settings(scenario).sitter_list
    first_cat = lines.index("Cat | Feeders show food")
    await site.post(f"{PAGE}/sitter/{first_cat}/move", data={"csrf": csrf, "to": "down"})
    moved = settings(scenario).sitter_list
    assert moved.index("Cat | Fresh water") < moved.index("Cat | Feeders show food")
    await site.post(f"{PAGE}/sitter/{moved.index('Cat | Fresh water')}/delete",
                    data={"csrf": csrf})  # fmt: skip
    assert settings(scenario).sitter_list == (
        "Parrot | Fresh water",
        "Parrot | Top up seed",
        "Parrot | Cover the cage at dusk",
        "Cat | Feeders show food",
        "Cat | Litter box clean",
        "Cat | Brush her",
        "Fish | A pinch",
    )
    hours = {"csrf": csrf, "shown": "trips.sitter_from trips.sitter_until",  # ST4: from the model
             "back": f"{PAGE}#sitter-hours"}  # fmt: skip
    await site.post("/settings/household", data={**hours, "trips.sitter_from": "7",
                                                 "trips.sitter_until": "21"})  # fmt: skip
    assert (settings(scenario).sitter_from, settings(scenario).sitter_until) == (7, 21)
    refused = await site.post("/settings/household", data={
        **hours, "trips.sitter_from": "9", "trips.sitter_until": "9"})  # fmt: skip
    assert refused.status_code == 400 and "day ends after it starts" in refused.text
    assert (settings(scenario).sitter_from, settings(scenario).sitter_until) == (7, 21)


async def test_only_an_admin_changes_them(scenario: Scenario, site: httpx.AsyncClient) -> None:
    csrf = await signed_in(scenario, site, "Husband")
    page = (await site.get(PAGE)).text
    assert "Fill all the feeders" in page and "Only an admin can change these lists." in page
    assert f'action="{PAGE}/job"' not in page
    before = settings(scenario).template
    await site.post(f"{PAGE}/packing", data={"csrf": csrf, "what": "Sunglasses"})
    assert settings(scenario).template == before


async def test_the_module_page_links_to_them_and_its_save_leaves_them_alone(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await signed_in(scenario, site)
    page = (await site.get("/modules/trips")).text
    assert f'href="{PAGE}#jobs"' in page and f'href="{PAGE}#sitter"' in page
    assert 'name="template"' not in page and 'name="sitter_list"' not in page
    before = settings(scenario)
    done = await site.post("/modules/trips/household", data={"csrf": csrf, "ready_days": "5"})
    assert done.status_code == 303
    after = settings(scenario)
    assert after.ready_days == 5
    assert (after.template, after.sitter_list) == (before.template, before.sitter_list)


def test_sitter_hours_saved_the_wrong_way_round_go_back_to_the_usual(scenario: Scenario) -> None:
    """ST4: Settings took an end before the start; the model refuses it now, so one that was
    saved is put right before it's read."""
    sql = (resources.files("themi_home") / "trips_schema" / "0005_sitter_hours.sql").read_text()
    store = scenario.app.store
    store.set_household_value("trips", "sitter_from", 10)
    store.db.execute(sql)
    assert settings(scenario).sitter_from == 10  # a good one is left as it is
    store.set_household_value("trips", "sitter_from", 21)  # past the usual end
    store.db.execute(sql)
    assert (settings(scenario).sitter_from, settings(scenario).sitter_until) == (8, 20)
