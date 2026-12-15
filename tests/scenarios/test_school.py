"""The School age stage (Children: School Age Plan, KS prompts): five to nine."""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import httpx
import pytest

from tests.fixtures.web import flash, sign_in, site
from tests.scenarios.harness import Scenario
from themi import clock
from themi.accounts import Child, InvalidValue, PermissionDenied
from themi.core import keys
from themi.standard.repeat import Repeat
from themi.standard.tasks import Task
from themi_home.little import LittleSettings
from themi_home.school import SchoolJobs, SchoolSettings, season_end

__all__ = ["site"]

PACIFIC = ZoneInfo("America/Los_Angeles")
BORN = date(2021, 8, 14)  # seven on the day below


@pytest.fixture
def at_seven() -> None:
    """Allie at seven, a Tuesday afternoon in early spring."""
    clock.freeze(datetime(2028, 3, 21, 15, 30, tzinfo=PACIFIC))


def allie_school(scenario: Scenario, *, from_little: bool = True) -> Child:
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    store = scenario.app.store
    allie = store.create_child(erin, "Alex", BORN, nickname="Allie")
    store.add_guardian(erin, allie.id, husband.id)
    children = scenario.app.services.get(keys.children)
    if from_little:
        children.turn_on(erin, allie.id, "little")
    children.turn_on(erin, allie.id, "school")
    return store.get_child(allie.id)


def jobs(scenario: Scenario) -> SchoolJobs:
    return scenario.app.services.get(keys.school_jobs)


async def chore(scenario: Scenario, title: str, who: str = "Erin") -> Task:
    """A family chore: weekly, on someone's list."""
    board = scenario.app.services.get(keys.taskboard)
    member = scenario.member(who)
    task = await board.create(member, title, "physical", 2, nudge=False, assignee=member)
    return await board.set_schedule(task.id, member, repeat=Repeat("weekly", weekdays=(1,)))


async def family_chores(scenario: Scenario) -> dict[str, Task]:
    return {
        "birds": await chore(scenario, "Feed the birds", "Husband"),
        "table": await chore(scenario, "Set the table"),
        "plants": await chore(scenario, "Water the plants"),
        "recycling": await chore(scenario, "Sort the recycling", "Husband"),
        "cage": await chore(scenario, "Clean the bird cage"),
    }


# ----- KS1: the stage module and chosen jobs ----------------------------------------------------


async def test_school_age_moves_her_settings_across(scenario: Scenario, at_seven: None) -> None:
    store = scenario.app.store
    store.set_household_value(LittleSettings.module, "allergies", "Peanuts")
    store.set_household_value(LittleSettings.module, "her_events", ["soccer"])
    allie_school(scenario)
    school = store.household(SchoolSettings)
    assert school.allergies == "Peanuts" and school.her_events == ("soccer",)


async def test_she_chooses_one_to_three_and_they_leave_the_owners_list(
    scenario: Scenario, at_seven: None
) -> None:
    allie = allie_school(scenario)
    chores = await family_chores(scenario)
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    choices = {c.task.title: c for c in jobs(scenario).choices(allie)}
    assert choices["Feed the birds"].owner == "Husband now"
    assert choices["Feed the birds"].note == "She could fill the feeder and feed the birds."
    assert choices["Clean the bird cage"].note == "Not yet · from age 9"
    assert not choices["Clean the bird cage"].allowed
    picked = jobs(scenario).choose(erin, allie.id, [chores["birds"].id, chores["table"].id])
    assert [j.title for j in picked] == ["Feed the birds", "Set the table"]
    assert picked[0].until_day == date(2028, 6, 15)  # the season's end
    board = scenario.app.services.get(keys.taskboard)
    assert chores["birds"].id not in {t.id for t in board.open_for(husband)}
    assert chores["table"].id not in {t.id for t in board.open_for(erin)}
    with pytest.raises(InvalidValue, match="Up to 3"):
        jobs(scenario).choose(erin, allie.id, [t.id for t in list(chores.values())[:4]])
    with pytest.raises(InvalidValue):  # not at her age
        jobs(scenario).choose(erin, allie.id, [chores["cage"].id])
    jobs(scenario).allow(erin, allie.id, chores["cage"].id)  # a parent says she can
    assert [j.title for j in jobs(scenario).choose(erin, allie.id, [chores["cage"].id])] == [
        "Clean the bird cage"
    ]
    assert chores["birds"].id in {t.id for t in board.open_for(husband)}  # back with him


async def test_none_is_a_fine_answer(scenario: Scenario, at_seven: None) -> None:
    allie = allie_school(scenario)
    await family_chores(scenario)
    assert jobs(scenario).choose(scenario.member("Erin"), allie.id, []) == []
    assert jobs(scenario).current_choosing(allie.id) == date(2028, 6, 15)


async def test_only_her_parents_choose(scenario: Scenario, at_seven: None) -> None:
    allie = allie_school(scenario)
    chores = await family_chores(scenario)
    gran = scenario.app.store.create_member(
        scenario.member("Erin"), "Gran", scenario.member("Husband").role
    )
    with pytest.raises(PermissionDenied):
        jobs(scenario).choose(gran, allie.id, [chores["birds"].id])


async def test_a_swap_and_giving_one_back(scenario: Scenario, at_seven: None) -> None:
    allie = allie_school(scenario)
    chores = await family_chores(scenario)
    erin = scenario.member("Erin")
    (birds,) = jobs(scenario).choose(erin, allie.id, [chores["birds"].id])
    plants = jobs(scenario).swap(erin, birds.id, chores["plants"].id)
    assert plants.title == "Water the plants" and plants.until_day == birds.until_day
    assert [j.title for j in jobs(scenario).jobs(allie.id)] == ["Water the plants"]
    jobs(scenario).drop(erin, plants.id)
    assert jobs(scenario).jobs(allie.id) == []
    board = scenario.app.services.get(keys.taskboard)
    assert chores["plants"].id in {t.id for t in board.open_for(erin)}


async def test_the_season_ends_and_the_next_choosing_is_offered(
    scenario: Scenario, at_seven: None
) -> None:
    allie = allie_school(scenario)
    chores = await family_chores(scenario)
    erin = scenario.member("Erin")
    jobs(scenario).choose(erin, allie.id, [chores["birds"].id])
    await scenario.run_periodic("school.seasons")
    assert not [m for m in scenario.inbox("Erin") if "jobs for the season" in m]  # not yet
    clock.freeze(datetime(2028, 6, 15, 9, 0, tzinfo=PACIFIC))
    await scenario.run_periodic("school.seasons")
    assert jobs(scenario).jobs(allie.id) == []  # nothing carries on unasked
    board = scenario.app.services.get(keys.taskboard)
    assert chores["birds"].id in {t.id for t in board.open_for(scenario.member("Husband"))}
    await scenario.advance(hours=26)  # a low line: at a good moment
    offered = [m for m in scenario.inbox("Erin") if "jobs for the season" in m]
    assert len(offered) == 1 and "/children/jobs" in offered[0]
    await scenario.run_periodic("school.seasons")
    await scenario.advance(hours=26)
    assert len([m for m in scenario.inbox("Erin") if "jobs for the season" in m]) == 1  # once


def test_a_season_ends_on_the_next_day_set() -> None:
    ends = ("03-15", "06-15", "09-15", "12-15")
    assert season_end(date(2028, 3, 21), ends) == date(2028, 6, 15)
    assert season_end(date(2028, 6, 12), ends) == date(2028, 9, 15)  # a week at least
    assert season_end(date(2028, 12, 20), ends) == date(2029, 3, 15)


async def test_choosing_on_the_page_has_no_points_totals_or_streaks(
    scenario: Scenario, site: httpx.AsyncClient, at_seven: None
) -> None:
    allie = allie_school(scenario)
    chores = await family_chores(scenario)
    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get("/children/jobs")).text
    assert "Which jobs does Allie want to own until 2028-06-15?" in page
    assert "Husband now" in page and "Not yet · from age 9" in page
    await site.post(
        "/children/jobs",
        data={"csrf": csrf, "child": allie.id, "action": "choose",
              "task": [chores["birds"].id, chores["plants"].id]},
    )  # fmt: skip
    said = await flash(site, f"/children/jobs?child={allie.id}")
    assert "Her jobs: Feed the birds, Water the plants." in said
    page = (await site.get("/children/jobs")).text.lower()
    for word in ("point", "streak", "total", "score", "star", "reward"):
        assert word not in page
    card = (await site.get("/children")).text
    assert '<a href="/children/jobs">Her jobs</a>' in card
