"""EM2a: burnout mode is a state the energy model sees. Erin's burnout week leaves her
hour-of-week baseline as it was, and Themi's context names it instead of an energy word.
The clock starts on Wednesday 21 October 2026 at 09:00, Pacific time."""

from __future__ import annotations

from tests.scenarios.harness import Scenario
from tests.scenarios.test_burnout import turn_on
from themi.channels.outbox import Priority


def cells(scenario: Scenario) -> list[dict]:
    return scenario.app.db.query(
        "SELECT hour_of_week, mean, n FROM energy_baseline WHERE member_id = 1 ORDER BY 1"
    )


async def test_an_ignored_message_in_burnout_mode_teaches_nothing(scenario: Scenario) -> None:
    await turn_on(scenario)
    before = cells(scenario)
    erin = scenario.member("Erin")
    # Meal nudges still come in burnout mode (F22d); this one goes unanswered.
    await scenario.app.outbox.send(erin, "Lunch?", priority=Priority.NORMAL, kind="meal")
    await scenario.advance(hours=4)
    assert scenario.app.services.outcomes is not None
    scenario.app.services.outcomes.expire()  # the energy.expire_outcomes job
    ignored = scenario.app.db.scalar(
        "SELECT COUNT(*) FROM prompt_outcomes WHERE member_id = 1 AND outcome = 'ignored'"
    )
    assert ignored >= 1
    assert cells(scenario) == before


async def test_the_context_names_the_state(scenario: Scenario) -> None:
    await turn_on(scenario)
    scenario.primary.queue_text("Here's the list.")
    await scenario.say("Erin", "what's on my list?")
    context = scenario.primary.requests[-1].messages[-1].text
    assert "How Erin seems: resting (burnout mode" in context


async def test_ending_burnout_ends_the_state(scenario: Scenario) -> None:
    await turn_on(scenario)
    scenario.primary.queue_tool_call("end_burnout", {})
    scenario.primary.queue_text("Welcome back.")
    await scenario.say("Erin", "I'm out of burnout mode")
    assert (
        scenario.app.db.scalar(
            "SELECT COUNT(*) FROM energy_states WHERE kind = 'burnout' AND ended_at IS NULL"
        )
        == 0
    )
