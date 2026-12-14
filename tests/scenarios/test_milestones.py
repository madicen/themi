"""KG1-KG4: her milestones and firsts, one private record for the parents and the
pediatrician. Never a score, never a comparison."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from tests.scenarios.harness import Scenario
from tests.scenarios.test_baby import allie_as_a_baby, result
from themi import clock
from themi.accounts import Role
from themi.core import keys
from themi_home.milestones import Milestones

PACIFIC = ZoneInfo("America/Los_Angeles")


@pytest.fixture
def afternoon() -> None:
    clock.freeze(datetime(2026, 12, 13, 15, 30, tzinfo=PACIFIC))


def milestones(scenario: Scenario) -> Milestones:
    found = scenario.app.services.maybe(keys.milestones)
    assert found is not None
    return found


async def noted(scenario: Scenario, who: str, words: str, when: str = "", **more: Any) -> str:
    scenario.primary.queue_tool_call(
        "note_milestone", {"child": "", "words": words, "when": when, **more}
    )
    scenario.primary.queue_text("Kept.")
    await scenario.say(who, words)
    return result(scenario)


async def test_a_first_is_kept_in_their_words(scenario: Scenario, afternoon: None) -> None:
    allie = allie_as_a_baby(scenario)
    said = await noted(scenario, "Husband", "First time she grabbed Dad's glasses")
    assert said == 'Kept for Allie, today: "First time she grabbed Dad\'s glasses".'
    (entry,) = milestones(scenario).entries(scenario.member("Erin"), allie.id)
    assert entry.kind == "first" and entry.words == "First time she grabbed Dad's glasses"
    assert entry.by_name == "Husband" and entry.seen_on == date(2026, 12, 13)
    raw = scenario.app.store.db.one("SELECT * FROM milestones")
    assert raw is not None and b"glasses" not in bytes(raw["details"])


async def test_read_back_by_month(scenario: Scenario, afternoon: None) -> None:
    allie_as_a_baby(scenario)
    await noted(scenario, "Erin", "She laughed at the dog for the first time", "Oct 20")
    await noted(scenario, "Erin", "She rolled over at Grandma's, onto the rug", "yesterday")
    await noted(scenario, "Husband", "Found her toes", "")
    scenario.primary.queue_tool_call(
        "child_milestones", {"child": "", "action": "story", "about": ""}
    )
    scenario.primary.queue_text("Here they are.")
    await scenario.say("Erin", "what were her firsts?")
    assert result(scenario) == (
        'December 2026: "Found her toes" (Dec 13); "She rolled over at Grandma\'s, onto the '
        'rug" (Dec 12)\n'
        'October 2026: "She laughed at the dog for the first time" (Oct 20)'
    )  # November had nothing kept: it isn't there
    scenario.primary.queue_tool_call(
        "child_milestones", {"child": "", "action": "find", "about": "laugh"}
    )
    scenario.primary.queue_text("October 20.")
    await scenario.say("Husband", "when did she first laugh?")
    assert result(scenario) == 'Oct 20: "She laughed at the dog for the first time" (Erin).'


async def test_only_her_guardians_see_it(scenario: Scenario, afternoon: None) -> None:
    allie = allie_as_a_baby(scenario)
    await noted(scenario, "Erin", "She rolled over!")
    grandma = scenario.app.store.create_member(scenario.member("Erin"), "Grandma", Role.MEMBER)
    with pytest.raises(PermissionError):
        milestones(scenario).entries(grandma, allie.id)
    assert milestones(scenario).kept_for(grandma) == []
