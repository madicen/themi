"""WS11: Family and Children. People are cards in their colour, the colour is picked here (the
wall's choice, DC14), an invite code is shown big with Copy and how long it lasts, the time zone
is a place; a child's card says her stage and the next one plainly, in her own pronouns."""

from __future__ import annotations

import re
from datetime import date, timedelta

import httpx

from tests.fixtures.family import adults
from tests.fixtures.web import sign_in, web_client
from tests.integration.test_wall_screen import wall
from tests.scenarios.harness import Scenario
from themi import clock
from themi.accounts import Family
from themi.core import keys
from themi.core.colours import Colours, key_of
from themi.web.zones import place_of, zone_of
from themi_home.wall_columns import WallColumns

__all__ = ["wall"]

BORN = date(2019, 3, 2)  # seven on 21 October 2026


def text(page: str) -> str:
    return page.replace("&#39;", "'")


def selected(page: str, name: str) -> str | None:
    """The option chosen in a select."""
    found = re.search(rf'<select name="{name}">(.*?)</select>', page, re.S)
    assert found is not None, name
    hit = re.search(r'<option value="([^"]+)"\s*selected', found[1])
    return hit[1] if hit else None


async def test_a_colour_picked_on_family_is_the_walls_and_the_pictures(wall: Scenario) -> None:
    erin = wall.member("Erin")
    async with web_client(wall) as site:
        csrf = await sign_in(wall, site, "Erin")
        page = (await site.get("/family")).text
        assert 'id="colours"' in page
        said = await site.post(
            "/family/colours",
            data={"csrf": csrf, f"tone_{key_of(erin)}": "p4", "tone_together": "family"},
        )
        assert said.headers["location"] == "/family#colours"
        frames = (await site.get("/wall/frames")).text
        assert selected(frames, f"tone_{key_of(erin)}") == "p4"
        family = (await site.get("/family")).text
    members = wall.app.store.list_members()
    assert {p.key: p.tone for p in WallColumns(wall.app.db).layout(members)}[key_of(erin)] == "p4"
    assert Colours(wall.app.services).of(erin) == "p4"  # what the morning picture draws with
    card = family[family.index(f'id="person-{erin.id}"') :][:400]
    assert 'class="avatar tone-p4"' in card


async def test_a_colour_thats_not_one_is_left_as_it_was(wall: Scenario) -> None:
    erin = wall.member("Erin")
    before = Colours(wall.app.services).of(erin)
    async with web_client(wall) as site:
        csrf = await sign_in(wall, site, "Erin")
        await site.post("/family/colours", data={"csrf": csrf, f"tone_{key_of(erin)}": "pink"})
    assert Colours(wall.app.services).of(erin) == before


async def test_without_home_no_colours_to_pick(scenario: Scenario, site: httpx.AsyncClient) -> None:
    """The default household has no Wall module: the cards keep their default colour, and
    there's nothing to pick."""
    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get("/family")).text
    assert 'id="colours"' not in page and 'class="avatar tone-p' in page
    said = await site.post("/family/colours", data={"csrf": csrf, "tone_m1": "p4"})
    assert said.status_code == 303 and said.headers["location"] == "/family"


async def test_an_invite_big_with_copy_and_its_lifetime(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    page = text(
        (
            await site.post(
                "/family/members", data={"csrf": csrf, "name": "Grandma", "role": "member"}
            )
        ).text
    )
    code = re.search(r'<p class="invite-code" id="invite-code">([A-Z0-9]{4}-[A-Z0-9]{4})</p>', page)
    assert code is not None
    assert f'<code id="invite-command">/start {code[1]}</code>' in page
    assert 'data-copy="#invite-command"' in page
    # 9 am Wednesday, Pacific: it lasts a day
    assert "It works once, until Thursday at 9 am (24 hours)." in page
    again = (await site.get("/family")).text
    assert code[1] not in again  # shown once, on the page that made it


def test_a_place_name_and_back() -> None:
    assert place_of("America/Los_Angeles") == "Los Angeles (America)"
    assert place_of("America/Argentina/Salta") == "Salta (Argentina)"
    assert place_of("UTC") == "UTC"
    assert zone_of("Los Angeles (America)") == "America/Los_Angeles"
    assert zone_of("los angeles") == "America/Los_Angeles"
    assert zone_of("Europe/London") == "Europe/London"
    assert zone_of("Moon Base") == "Moon Base"  # the store refuses it in its own words


async def test_the_time_zone_is_a_place_round_trip(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get("/family")).text
    assert 'name="timezone" value="Los Angeles (America)"' in page

    def family() -> Family:
        found = scenario.app.store.get_family()
        assert found is not None
        return found

    name = family().name
    await site.post("/family", data={"csrf": csrf, "name": name, "timezone": "London (Europe)"})
    assert family().timezone == "Europe/London"
    assert 'name="timezone" value="London (Europe)"' in (await site.get("/family")).text
    await site.post(
        "/family", data={"csrf": csrf, "name": name, "timezone": "Los Angeles (America)"}
    )
    assert family().timezone == "America/Los_Angeles"


async def test_children_link_from_family_to_their_card(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin = scenario.member("Erin")
    kid = scenario.app.store.create_child(
        erin, "Robin", BORN, pronouns="he", guardians=adults(scenario.app.store)
    )
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/family")).text
    assert f'href="/children#child-{kid.id}"' in page


async def test_a_child_with_he_him_and_they_them(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin = scenario.member("Erin")
    store = scenario.app.store
    robin = store.create_child(erin, "Robin", BORN, pronouns="he", guardians=adults(store))
    sky = store.create_child(
        erin, "Skyler", BORN, nickname="Sky", pronouns="they", guardians=adults(store)
    )
    await sign_in(scenario, site, "Erin")
    page = text((await site.get("/children")).text)
    his = page[page.index(f'id="child-{robin.id}"') : page.index(f'id="child-{sky.id}"')]
    theirs = page[page.index(f'id="child-{sky.id}"') :]
    assert "His name and pronouns" in his and "Type his name to confirm" in his
    assert "Their name and pronouns" in theirs and "Type their name to confirm" in theirs
    assert " her " not in his and " she " not in his
    assert " her " not in theirs and " she " not in theirs
    assert "he/him" in his and "they/them" in theirs


async def test_a_childs_name_changed_in_place(scenario: Scenario, site: httpx.AsyncClient) -> None:
    erin = scenario.member("Erin")
    store = scenario.app.store
    kid = store.create_child(erin, "Alex", BORN, pronouns="she", guardians=adults(store))
    csrf = await sign_in(scenario, site, "Erin")
    said = await site.post(f"/family/children/{kid.id}/name",
                           data={"csrf": csrf, "name": "Alex", "nickname": "Allie"})  # fmt: skip
    assert said.headers["location"] == f"/children#child-{kid.id}"
    assert store.get_child(kid.id).called == "Allie"
    refused = await site.post(f"/family/children/{kid.id}/name",
                              data={"csrf": csrf, "name": "Erin", "nickname": ""})  # fmt: skip
    assert refused.status_code == 303 and store.get_child(kid.id).name == "Alex"


async def test_a_childs_name_is_only_her_guardians_to_change(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    store = scenario.app.store
    kid = store.create_child(erin, "Alex", BORN, pronouns="she", guardians=adults(store))
    clock.advance(timedelta(days=2))  # past the first day, when an added guardian is undone
    store.ask_child_change(erin, kid.id, "remove_guardian", husband.id)
    store.say_yes(husband, store.child_changes(kid.id)[0].id)
    csrf = await sign_in(scenario, site, "Husband")
    await site.post(f"/family/children/{kid.id}/name",
                    data={"csrf": csrf, "name": "Al", "nickname": ""})  # fmt: skip
    assert store.get_child(kid.id).name == "Alex"


async def test_the_stage_words(scenario: Scenario, site: httpx.AsyncClient) -> None:
    """Her stage as a chip; the next one said plainly, and that nothing turns on by itself."""
    erin = scenario.member("Erin")
    kid = scenario.app.store.create_child(
        erin, "Alex", BORN, pronouns="he", guardians=adults(scenario.app.store)
    )
    children = scenario.app.services.get(keys.children)
    await sign_in(scenario, site, "Erin")
    page = text((await site.get("/children")).text)
    assert '<span class="chip">No stage yet</span>' in page
    assert "Next: Baby, from birth. A guardian turns it on when he's ready" in page
    children.turn_on(erin, kid.id, "baby")
    page = text((await site.get("/children")).text)
    assert '<span class="chip info">Baby</span>' in page
    assert "Next: Little, from about age 1." in page
    assert "nothing turns on by itself." in page
