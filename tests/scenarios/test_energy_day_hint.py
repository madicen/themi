"""EM4: asking for fewer things is a sign the day's a lot. After "Too much today" (or
focus_now, or Just one thing), the chores Themi offers that day are the light ones.
The clock starts on Wednesday 21 October 2026 at 09:00, Pacific time."""

from __future__ import annotations

from tests.scenarios.harness import Scenario
from themi.core import keys


async def test_too_much_today_makes_today_a_light_one(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    energy = scenario.app.services.energy
    assert energy.suggested_level(erin) != "low"  # 9 am on the prior curve: steady
    focus = scenario.app.services.get(keys.focus)
    await focus.send(erin)
    assert energy.suggested_level(erin) == "low"
    hints = scenario.app.db.query("SELECT note FROM energy_signals WHERE source = 'day_hint'")
    assert [h["note"] for h in hints] == ["asked for fewer things today"]


async def test_two_sessions_stopped_in_a_day(scenario: Scenario) -> None:
    from tests.scenarios.test_body_double import start, taxes

    task = await taxes(scenario)
    body_double = scenario.app.services.get(keys.body_double)
    for _ in range(2):
        await start(scenario, "pomodoro the taxes", mode="sprint", task_id=task.id)
        assert await body_double.stop_for_other(scenario.member("Erin"), "stopped")
    outcomes = scenario.app.db.query("SELECT outcome FROM body_double_sessions")
    assert [o["outcome"] for o in outcomes] == ["stopped", "stopped"]
    hints = scenario.app.db.query("SELECT note FROM energy_signals WHERE source = 'day_hint'")
    assert [h["note"] for h in hints] == ["two sessions stopped today"]
