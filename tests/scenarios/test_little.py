"""KL1-KL8: the Little stage, one to five. She joins the family's work; nothing counts it."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from tests.fixtures.web import flash, sign_in, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_baby import BORN
from themi import clock
from themi.accounts import Child, PermissionDenied, Role
from themi.core import keys
from themi_home.baby import BabySettings
from themi_home.little import SEED, HelpLibrary, LittleSettings, months_from_words

PACIFIC = ZoneInfo("America/Los_Angeles")


@pytest.fixture
def at_two() -> None:
    """Allie at two (born 14 Aug 2026), a Tuesday afternoon."""
    clock.freeze(datetime(2028, 9, 5, 15, 30, tzinfo=PACIFIC))


def allie_little(scenario: Scenario, *, from_baby: bool = True) -> Child:
    erin = scenario.member("Erin")
    allie = scenario.app.store.create_child(erin, "Alex", BORN, nickname="Allie")
    children = scenario.app.services.get(keys.children)
    if from_baby:
        children.turn_on(erin, allie.id, "baby")
    children.turn_on(erin, allie.id, "little")
    return allie


def library(scenario: Scenario) -> HelpLibrary:
    found = scenario.app.services.maybe(keys.help_library)
    assert found is not None
    return found


# ----- KL1 ---------------------------------------------------------------------------------


async def test_little_moves_her_settings_and_the_baby_module_stops(
    scenario: Scenario, at_two: None
) -> None:
    erin = scenario.member("Erin")
    store = scenario.app.store
    allie = store.create_child(erin, "Alex", BORN, nickname="Allie")
    children = scenario.app.services.get(keys.children)
    children.turn_on(erin, allie.id, "baby")
    store.save_household(
        erin, BabySettings, contacts=("Pediatrician (555) 010-1000",), allergies="Peanuts"
    )
    logs = scenario.app.services.get(keys.baby_logs)
    assert [b.id for b in logs.babies()] == [allie.id]
    children.turn_on(erin, allie.id, "little")
    little = store.household(LittleSettings)
    assert little.contacts == ("Pediatrician (555) 010-1000",)
    assert little.allergies == "Peanuts"
    assert logs.babies() == []  # the Baby stage no longer acts for her
    assert children.in_stage(allie.id, "little")


async def test_a_guardian_turns_little_on_never_a_birthday(
    scenario: Scenario, at_two: None
) -> None:
    erin = scenario.member("Erin")
    allie = scenario.app.store.create_child(erin, "Alex", BORN, nickname="Allie")
    children = scenario.app.services.get(keys.children)
    offered = children.offered(allie, clock.now().date())
    assert offered is not None and offered.id == "little"
    assert children.stage(allie.id) is None


async def test_the_help_library_is_seeded_and_matches_by_title_and_age(
    scenario: Scenario, at_two: None
) -> None:
    help_library = library(scenario)
    entries = help_library.entries()
    assert len(entries) == len(SEED) >= 40
    at_two_lines = [e.line for e in help_library.for_chore("Fold the laundry", 24)]
    assert "She could match the socks." in at_two_lines
    assert "She could fold the washcloths and small towels." not in at_two_lines
    at_four = [e.line for e in help_library.for_chore("Fold the laundry", 48)]
    assert "She could fold the washcloths and small towels." in at_four
    assert help_library.for_chore("Pay the water bill", 24) == []  # "water" isn't "plants"…
    assert [e.line for e in help_library.for_chore("Water the plants", 24)] == [
        "She could water them with a small cup."
    ]


async def test_parents_edit_the_library_and_put_back_the_start(
    scenario: Scenario, at_two: None
) -> None:
    allie_little(scenario)
    help_library = library(scenario)
    erin = scenario.member("Erin")
    added = help_library.add(erin, "compost", 24, 60, "She could carry the peelings out.")
    assert [e.line for e in help_library.for_chore("Empty the compost", 30)] == [added.line]
    help_library.change(erin, added.id, "compost", 24, 60, "She could tip the peelings in.")
    assert help_library.for_chore("compost", 30)[0].line == "She could tip the peelings in."
    help_library.remove(erin, added.id)
    assert help_library.for_chore("compost", 30) == []
    first = help_library.entries()[0]
    help_library.remove(erin, first.id)
    help_library.put_back(erin)
    assert len(help_library.entries()) == len(SEED)
    assert months_from_words("2½") == 30 and months_from_words("30 months") == 30


async def test_only_a_parent_edits_the_library(scenario: Scenario, at_two: None) -> None:
    allie_little(scenario)
    grandma = scenario.app.store.create_member(scenario.member("Erin"), "Grandma", Role.MEMBER)
    with pytest.raises(PermissionDenied):
        library(scenario).add(grandma, "x", 12, 24, "y")


async def test_the_library_page_and_the_not_offered_note(scenario: Scenario, at_two: None) -> None:
    allie_little(scenario)
    async with web_client(scenario) as client:
        csrf = await sign_in(scenario, client, "Erin")
        page = await client.get("/children/help")
        assert page.status_code == 200 and "She could match the socks." in page.text
        response = await client.post(
            "/children/help",
            data={"csrf": csrf, "action": "add", "pattern": "compost", "from": "2",
                  "to": "5", "line": "She could carry the peelings out."},
        )  # fmt: skip
        assert response.status_code == 303
        assert "Added." in await flash(client, "/children/help")
        assert library(scenario).for_chore("compost", 30)
        module = await client.get("/modules/children_little")
        text = module.text.casefold()
        assert "not offered" in text and "stickers" in text
        for word in ("reward points", "streak counter", "earn stars"):
            assert word not in text
