"""EM3: things done, credited to whoever did them (the Energy Model Plan's "What people do").

A task done, a routine finished, a work session ended and a cook finished are evidence for
the person who did them, under their "things done" switch. What a device saw done (the dryer
starting, the robot clearing itself) is nobody's. The clock starts on Wednesday 21 October
2026 at 09:00, Pacific time."""

from __future__ import annotations

from datetime import date

import pytest

from tests.scenarios.harness import Scenario
from tests.scenarios.test_body_double import board, start, taxes
from themi.accounts import SYSTEM
from themi.energy.model import DONE_OVERDUE, DONE_PER_EFFORT, EnergyModel
from themi_home.body_double import SESSION_SIGNALS
from themi_home.cooking import COOKING_SIGNALS


def done_signals(scenario: Scenario, name: str) -> list[tuple[str, float]]:
    rows = scenario.app.db.query(
        "SELECT source, value FROM energy_signals WHERE member_id = ? "
        "AND source IN ('done', 'session') ORDER BY id",
        (scenario.member(name).id,),
    )
    return [(r["source"], r["value"]) for r in rows]


async def test_a_task_done_is_a_little_evidence_of_room(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    task = await board(scenario).create(erin, "Clean the bathroom", "physical", 3)
    await board(scenario).complete(task.id, erin, interactive=True)
    assert done_signals(scenario, "Erin") == [("done", pytest.approx(DONE_PER_EFFORT * 3))]
    assert done_signals(scenario, "Husband") == []


async def test_an_overdue_one_counts_a_bit_more(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    task = await board(scenario).create(erin, "Return the library books", "errand", 1,
                                        date(2026, 10, 19), assignee=erin)  # fmt: skip
    await board(scenario).complete(task.id, erin)
    assert done_signals(scenario, "Erin") == [
        ("done", pytest.approx(DONE_PER_EFFORT + DONE_OVERDUE))
    ]


async def test_only_the_one_who_did_it(scenario: Scenario) -> None:
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    task = await board(scenario).create(erin, "Take the bins out", "physical", 1, assignee=erin)
    await board(scenario).complete(task.id, husband)
    assert done_signals(scenario, "Erin") == []
    assert [s for s, _ in done_signals(scenario, "Husband")] == ["done"]


async def test_seen_by_a_device_is_nobodys(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    task = await board(scenario).create(erin, "Move the wash to the dryer", "physical", 1)
    await board(scenario).complete(task.id, erin, credited=False)
    assert done_signals(scenario, "Erin") == []
    assert board(scenario).uncredited == set()


async def test_the_switch(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    scenario.app.store.update_settings(SYSTEM, erin.id, tracking={"things_done": False})
    task = await board(scenario).create(erin, "Clean the bathroom", "physical", 3)
    await board(scenario).complete(task.id, erin)
    assert done_signals(scenario, "Erin") == []


async def test_a_big_task_done_lifts_the_read(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    energy = scenario.app.services.energy
    assert isinstance(energy, EnergyModel)
    before = energy.capacity(erin)
    task = await taxes(scenario)  # effort 4
    await board(scenario).complete(task.id, erin, interactive=True)
    assert energy.capacity(erin) == pytest.approx(before + 8 * DONE_PER_EFFORT * 4)


async def test_a_body_double_finished_and_stopped(scenario: Scenario) -> None:
    task = await taxes(scenario)
    await start(scenario, "pomodoro the taxes", mode="sprint", task_id=task.id)
    scenario.primary.queue_tool_call("end_body_double", {"finished": True})
    scenario.primary.queue_text("Well done.")
    await scenario.say("Erin", "I'm done!")
    assert ("session", SESSION_SIGNALS["finished"]) in done_signals(scenario, "Erin")


def test_the_session_values() -> None:
    assert SESSION_SIGNALS == {"finished": 1.0, "stopped": -0.5, "left": -1.0}
    assert COOKING_SIGNALS["finished"] > 0 > COOKING_SIGNALS["stopped"]


async def test_routine_checks_are_things_done_now(scenario: Scenario) -> None:
    energy = scenario.app.services.energy
    assert isinstance(energy, EnergyModel)
    assert energy.source_input["done"] == "things_done"
    assert "things_done" in scenario.app.store.tracking_inputs()


async def test_a_source_nobody_declared_records_nothing(scenario: Scenario) -> None:
    assert not scenario.app.services.energy.record(scenario.member("Erin"), "mystery", 1.0)
