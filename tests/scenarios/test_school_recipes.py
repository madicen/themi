"""KS8: her recipe night. Wednesday 21 October 2026; Allie is seven and Wednesday is her
night."""

from __future__ import annotations

from datetime import date, timedelta
from html import unescape

import httpx
import pytest

from tests.fakes.gdocs_api import FakeGdocs
from tests.fixtures.family import adults
from tests.fixtures.web import sign_in, site
from tests.scenarios.harness import Scenario
from tests.scenarios.test_cookbook import linked as linked  # a fixture
from tests.scenarios.test_cookbook_save import entry_in_doc, show
from tests.scenarios.test_cookbook_save import ready as ready
from themi import clock
from themi.accounts import Child, InvalidValue
from themi_home import keys
from themi_home.cooking import Session
from themi_home.cooking_screen import draw
from themi_home.recipes import Recipe
from themi_home.school import SchoolSettings

__all__ = ["site"]


def allie_seven(scenario: Scenario, night: str = "Wednesday") -> Child:
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    store = scenario.app.store
    allie = store.create_child(
        erin, "Alex", date(2019, 8, 14), nickname="Allie", pronouns="she", guardians=adults(store)
    )
    store.add_guardian(erin, allie.id, husband.id)
    scenario.app.services.get(keys.children).turn_on(erin, allie.id, "school")
    store.save_household(erin, SchoolSettings, recipe_night=night)
    return store.get_child(allie.id)


async def cook_brownies(scenario: Scenario) -> tuple[Session, Recipe]:
    await show(scenario)
    cooking = scenario.app.services.get(keys.cooking)
    brownies = next(r for r in scenario.app.services.get(keys.recipes).all(source="web"))
    scenario.primary.queue_structured(
        {"lines": [{"n": n, "item": i, "quantity": "", "unit": "", "note": "",
                    "optional": False, "staple": False}
                   for n, i in enumerate(["flour", "cocoa", "sugar"], start=1)]}
    )  # fmt: skip
    return await cooking.start(scenario.member("Erin"), brownies), brownies


async def test_the_session_carries_her_name(
    scenario: Scenario, ready: FakeGdocs, site: httpx.AsyncClient
) -> None:
    allie_seven(scenario)
    clock.advance(timedelta(hours=8))  # 5 pm
    await sign_in(scenario, site, "Erin")
    session, brownies = await cook_brownies(scenario)
    scenario.app.services.get(keys.kid_steps).toggle(scenario.member("Erin"), brownies, 1)
    cooking = scenario.app.services.get(keys.cooking)
    state = draw(cooking, session, brownies, scenario.member("Erin"))
    assert state["with_her"] == "Allie"
    view = unescape((await site.get("/session/cook/view")).text)
    assert "Allie's recipe night" in view
    session.phase, session.step = "cook", 1
    state = draw(cooking, session, brownies, scenario.member("Erin"))
    assert state["step"]["kid"] == "Allie"


async def test_her_recipe_is_saved_to_the_cookbook_as_hers(
    scenario: Scenario, ready: FakeGdocs, site: httpx.AsyncClient
) -> None:
    allie_seven(scenario)
    clock.advance(timedelta(hours=8))
    session, brownies = await cook_brownies(scenario)
    await scenario.app.services.get(keys.cooking).finish(session)
    await sign_in(scenario, site, "Husband")
    page = unescape((await site.get(f"/recipes/{brownies.id}")).text)
    assert "Allie's recipe" in page
    await scenario.tap("Erin", "Save to cookbook")
    await scenario.tap("Erin", "Go ahead")
    entry = entry_in_doc(ready)
    last_step = entry.index(("Mix and bake for 25 minutes.", "NORMAL_TEXT"))
    assert entry[last_step + 1] == ("Allie's recipe.", "NORMAL_TEXT")  # with its notes


async def test_another_night_is_as_before(scenario: Scenario, ready: FakeGdocs) -> None:
    allie_seven(scenario, night="Thursday")
    clock.advance(timedelta(hours=8))
    session, brownies = await cook_brownies(scenario)
    cooking = scenario.app.services.get(keys.cooking)
    assert "with_her" not in draw(cooking, session, brownies, scenario.member("Erin"))
    await cooking.finish(session)
    assert scenario.app.db.query("SELECT * FROM child_recipes") == []


async def test_her_night_is_a_day_of_the_week(scenario: Scenario) -> None:
    with pytest.raises(InvalidValue):
        scenario.app.store.save_household(
            scenario.member("Erin"), SchoolSettings, recipe_night="Funday"
        )
