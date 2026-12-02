"""EM1: energy remarks said in conversation mode reach the energy model.

From the Energy Model Plan's review of the Pi (2026-12-01): with conversation mode on, the chat
reply has no tools and the sidecar couldn't log energy, so only the regex backstop caught
anything. Now the sidecar records remarks too, and the backstop runs after its pass, so a
remark is counted once. The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from tests.scenarios.harness import Scenario
from tests.scenarios.test_conversation_mode import chat_on
from tests.scenarios.test_sidecar import chat, logged, reactions


def signals(scenario: Scenario) -> list[tuple[str, float]]:
    rows = scenario.app.db.query(
        "SELECT source, value FROM energy_signals WHERE member_id = 1 "
        "AND source IN ('text_note', 'day_level') ORDER BY id"
    )
    return [(r["source"], r["value"]) for r in rows]


async def test_a_remark_the_regex_misses_is_recorded_by_the_sidecar(scenario: Scenario) -> None:
    await chat_on(scenario)
    await chat(
        scenario,
        "the dentist really took it out of me",
        "Dentists are a lot.",
        ("log_energy_note", {"effect": -2, "note": "dentist took it out of her"}),
    )
    assert signals(scenario) == [("text_note", -2.0)]
    assert reactions(scenario) == []  # recorded quietly: nothing said or shown
    assert len(logged(scenario)) == 1


async def test_a_day_level_and_a_drain_are_each_counted_once(scenario: Scenario) -> None:
    await chat_on(scenario)
    await chat(
        scenario,
        "it's a medium energy day, the dentist wiped me out",
        "That's a lot for one morning.",
        ("log_energy_level", {"level": "medium", "note": "medium energy day"}),
        ("log_energy_note", {"effect": -2, "note": "dentist wiped her out"}),
    )
    assert sorted(signals(scenario)) == [("day_level", 0.0), ("text_note", -2.0)]


async def test_the_backstop_still_catches_what_the_sidecar_skipped(scenario: Scenario) -> None:
    await chat_on(scenario)
    await chat(scenario, "honestly a medium energy day", "Fair enough.")
    assert signals(scenario) == [("day_level", 0.0)]


async def test_a_remark_about_the_partner_isnt_recorded(scenario: Scenario) -> None:
    await chat_on(scenario)
    await chat(
        scenario,
        "Husband is having a low energy day",
        "Sorry to hear it.",
        ("log_energy_level", {"level": "low", "note": "low energy day"}),
    )
    assert signals(scenario) == []
