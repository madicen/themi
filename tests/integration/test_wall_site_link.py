"""F66f (Michael's idea #290): the website links to the wall, which opens in a tab of its
own, for any signed-in member, when the wall module is on."""

from __future__ import annotations

import re

from tests.fixtures.web import sign_in, web_client
from tests.integration.test_wall_screen import wall
from tests.scenarios.harness import Scenario

__all__ = ["wall"]  # the fixture

LINK = re.compile(r'<a href="/wall" target="_blank" rel="noopener">The wall</a>')


async def test_bug_290_every_member_has_a_link_to_the_wall(wall: Scenario) -> None:
    for name in ("Erin", "Husband"):
        async with web_client(wall) as client:
            await sign_in(wall, client, name)
            home = (await client.get("/")).text
            more = (await client.get("/more")).text
            page = await client.get("/wall")
        assert LINK.search(home), name  # in the menu by their name
        assert 'href="/wall" target="_blank"' in more and "The wall" in more
        assert page.status_code == 200  # signed in, the wall opens in any browser


async def test_no_link_without_the_wall_module(scenario: Scenario) -> None:
    async with web_client(scenario) as client:
        await sign_in(scenario, client, "Erin")
        home = (await client.get("/")).text
        more = (await client.get("/more")).text
    assert 'href="/wall"' not in home and 'href="/wall"' not in more
