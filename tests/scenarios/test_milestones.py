"""KG1-KG4: her milestones and firsts, one private record for the parents and the
pediatrician. Never a score, never a comparison."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from tests.scenarios.harness import Scenario
from tests.scenarios.test_baby import allie_as_a_baby, result
from themi import clock
from themi.accounts import Role
from themi.core import keys
from themi_home.baby import BabySettings
from themi_home.milestones import Milestones

PACIFIC = ZoneInfo("America/Los_Angeles")


@pytest.fixture
def afternoon() -> None:
    clock.freeze(datetime(2026, 12, 13, 15, 30, tzinfo=PACIFIC))


def milestones(scenario: Scenario) -> Milestones:
    found = scenario.app.services.maybe(keys.milestones)
    assert found is not None
    return found


async def noted(
    scenario: Scenario,
    who: str,
    words: str,
    when: str = "",
    *,
    router: str | None = None,
    **more: Any,
) -> str:
    """`router`: what the router answers, when the words alone don't match."""
    if router is not None:
        scenario.primary.queue_structured({"item": router})
    call = {"child": "", "action": "keep", "words": words, "when": when, **more}
    scenario.primary.queue_tool_call("note_milestone", call)
    scenario.primary.queue_text("Kept.")
    await scenario.say(who, words)
    return result(scenario)


async def test_a_first_is_kept_in_their_words(scenario: Scenario, afternoon: None) -> None:
    allie = allie_as_a_baby(scenario)
    said = await noted(scenario, "Husband", "First time she grabbed Dad's glasses", router="none")
    assert said == (
        "Kept for Allie, today: \"First time she grabbed Dad's glasses\". It's kept as a first."
    )
    (entry,) = milestones(scenario).entries(scenario.member("Erin"), allie.id)
    assert entry.kind == "first" and entry.words == "First time she grabbed Dad's glasses"
    assert entry.by_name == "Husband" and entry.seen_on == date(2026, 12, 13)
    raw = scenario.app.store.db.one("SELECT * FROM milestones")
    assert raw is not None and b"glasses" not in bytes(raw["details"])


async def test_read_back_by_month(scenario: Scenario, afternoon: None) -> None:
    allie_as_a_baby(scenario)
    await noted(scenario, "Erin", "She laughed at the dog for the first time", "Oct 20")
    await noted(scenario, "Erin", "She rolled over at Grandma's, onto the rug", "yesterday")
    await noted(scenario, "Husband", "Found her toes", "", router="none")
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


# ----- KG2: the checklists ----------------------------------------------------------------

FORBIDDEN = re.compile(
    r"behind|on track|should|most babies|other (?:children|babies)|percentile|late\b|delay"
    r"|ahead|early\b|normal|worr",
    re.IGNORECASE,
)


async def test_a_match_and_just_a_first(scenario: Scenario, afternoon: None) -> None:
    allie = allie_as_a_baby(scenario)
    said = await noted(scenario, "Erin", "She rolled over at Grandma's, onto the rug")
    assert said == (
        'Kept for Allie, today: "She rolled over at Grandma\'s, onto the rug". That\'s "Rolls '
        'from tummy to back" on the CDC\'s 6 months checklist. Say "just a first" to keep it '
        "as a first only."
    )
    assert not any(r.op == "structured" for r in scenario.primary.requests)  # no model
    scenario.primary.queue_tool_call(
        "note_milestone", {"child": "", "action": "just_first", "words": "", "when": ""}
    )
    scenario.primary.queue_text("Done.")
    await scenario.say("Erin", "just a first")
    assert (
        result(scenario) == '"She rolled over at Grandma\'s, onto the rug" is kept as a first only.'
    )
    (entry,) = milestones(scenario).entries(scenario.member("Erin"), allie.id)
    assert entry.kind == "first" and entry.item is None


async def test_the_router_gets_only_the_sentence_and_her_age(
    scenario: Scenario, afternoon: None
) -> None:
    allie_as_a_baby(scenario)
    await noted(scenario, "Erin", "First time she grabbed Dad's glasses", router="none")
    said = await noted(scenario, "Erin", "She said mama!", router="12m.language.2")
    assert "Calls a parent" in said
    asked = [r for r in scenario.primary.requests if r.op == "structured"][-1]
    assert asked.prompt.endswith("Her age: 3 months.")
    assert "She said mama!" in asked.prompt
    assert "glasses" not in asked.prompt and "glasses" not in (asked.system or "")
    assert "Allie" not in (asked.system or "") and "Alex" not in asked.prompt


async def test_a_lost_skill_gets_the_line_once(scenario: Scenario, afternoon: None) -> None:
    allie_as_a_baby(scenario)
    scenario.app.store.save_household(
        scenario.member("Erin"), BabySettings, contacts=("Bayside Pediatrics (555) 010-7700",)
    )
    await noted(scenario, "Erin", "She rolled over!", "Dec 1")
    first = await noted(scenario, "Erin", "She stopped rolling over", action="stopped")
    assert first == (
        'Kept for Allie: "She stopped rolling over". When a child stops doing something she '
        "did before, it's worth a call to her pediatrician soon, without waiting for the next "
        "visit. Bayside Pediatrics (555) 010-7700."
    )
    again = await noted(scenario, "Husband", "she stopped rolling over", action="stopped")
    assert again == 'Kept for Allie: "she stopped rolling over".'


async def test_no_forbidden_words_in_any_reply(scenario: Scenario, afternoon: None) -> None:
    allie_as_a_baby(scenario)
    said = [
        await noted(scenario, "Erin", "She rolled over!"),
        await noted(scenario, "Erin", "Allie sat up on her own"),
        await noted(scenario, "Erin", "She blew raspberries at me", router="6m.language.2"),
        await noted(scenario, "Erin", "Smiled at the cat", router="none"),
    ]
    for text in said:
        assert not FORBIDDEN.search(text), text
