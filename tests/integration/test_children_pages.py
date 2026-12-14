"""KM1: adding a child on the family page."""

from __future__ import annotations

import httpx

from tests.fixtures.web import sign_in
from tests.scenarios.harness import Scenario


async def test_an_admin_adds_a_child_on_the_family_page(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    response = await site.post(
        "/family/children",
        data={"csrf": csrf, "name": "Alex", "nickname": "Allie", "birth_date": "2026-08-14"},
    )
    assert response.status_code == 303
    page = (await site.get("/family")).text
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
