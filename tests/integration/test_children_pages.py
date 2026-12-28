"""KM1: adding a child on the family page."""

from __future__ import annotations

from datetime import timedelta

import httpx

from tests.fixtures.family import guardian_boxes
from tests.fixtures.web import sign_in
from tests.scenarios.harness import Scenario
from themi import clock


async def test_an_admin_adds_a_child_on_the_family_page(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    response = await site.post(
        "/family/children",
        data={
            "csrf": csrf,
            "name": "Alex",
            "nickname": "Allie",
            "birth_date": "2026-08-14",
            **guardian_boxes(scenario.app.store),
        },
    )
    assert response.status_code == 303
    page = (await site.get("/children")).text
    assert "Allie is part of the household now." in page
    assert "Born August 14, 2026" in page
    store = scenario.app.store
    allie = store.child_by_name("Allie")
    assert allie is not None and store.member_by_name("Alex") is None
    bad = await site.post(
        "/family/children", data={"csrf": csrf, "name": "Sam", "birth_date": "soon"}
    )
    assert bad.status_code == 303
    assert "needs to be a date" in (await site.get("/family")).text


async def test_the_second_guardian_says_yes_on_the_children_page(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    await site.post(
        "/family/children",
        data={
            "csrf": csrf,
            "name": "Alex",
            "nickname": "Allie",
            "birth_date": "2026-08-14",
            **guardian_boxes(scenario.app.store),
        },
    )
    store = scenario.app.store
    allie = store.child_by_name("Allie")
    assert allie is not None
    clock.advance(timedelta(days=2))  # past the first day, when an added guardian is undone
    await site.post(
        f"/family/children/{allie.id}/remove", data={"csrf": csrf, "confirm_name": "allie"}
    )
    page = (await site.get("/children")).text
    assert "Asked. It happens once every guardian has said yes." in page
    assert "waiting for every guardian" in page
    (change,) = store.child_changes(allie.id)
    other = next(m for m in store.guardians(allie.id) if m.name != "Erin")
    assert store.say_yes(other, change.id) is None
    assert store.list_children() == []
