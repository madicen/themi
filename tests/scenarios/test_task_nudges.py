"""AR6a: a module's own nudge for its chore, and the changes it makes to a task quietly, go
through the task list."""

from __future__ import annotations

from datetime import timedelta

import pytest

from tests.scenarios.harness import Scenario
from themi import clock
from themi.channels.events import Button
from themi.core import keys
from themi.standard.tasks import Task, TaskBoard, TaskChange, nudged_task, nudges_for


@pytest.fixture
def board(scenario: Scenario) -> TaskBoard:
    return scenario.app.services.get(keys.taskboard)


async def chore(scenario: Scenario, board: TaskBoard) -> Task:
    erin = scenario.member("Erin")
    return await board.create(erin, "Empty the robot", "physical", 1, assignee=erin, nudge=False)


async def nudge(scenario: Scenario, board: TaskBoard, task: Task, name: str) -> None:
    await board.send_nudge(
        task,
        scenario.member(name),
        "The robot's full.",
        kind="vacuum",
        buttons=[Button("Done", "task", {"task": task.id, "action": "done"})],
        not_before=clock.now() + timedelta(hours=1),
    )


async def test_a_modules_nudge_is_one_of_the_tasks(scenario: Scenario, board: TaskBoard) -> None:
    task = await chore(scenario, board)
    await nudge(scenario, board, task, "Erin")
    (waiting,) = board.outbox.waiting(nudges_for(task.id))
    assert waiting["kind"] == "vacuum" and nudged_task(waiting) == task.id
    assert board.asked_at(task) is None and board.last_nudge_sent_at(task.id) is None
    await board.complete(task.id, scenario.member("Erin"))
    assert board.outbox.waiting(nudges_for(task.id)) == []  # withdrawn with it


async def test_a_new_nudge_replaces_theirs_and_keeps_the_others(
    scenario: Scenario, board: TaskBoard
) -> None:
    task = await chore(scenario, board)
    board.set_for_both(task.id, shared=True, either=True)
    task = board.get(task.id)
    assert task.shared and task.either
    for name in ("Erin", "Husband"):
        await nudge(scenario, board, task, name)
    board.withdraw_for(task, scenario.member("Erin"))
    (left,) = board.outbox.waiting(nudges_for(task.id))
    assert left["member_id"] == scenario.member("Husband").id
    board.set_for_both(task.id, shared=False)
    board.withdraw_for(board.get(task.id), scenario.member("Erin"))  # hers alone: all go
    assert board.outbox.waiting(nudges_for(task.id)) == []


async def test_quiet_changes_are_heard_by_nobody(scenario: Scenario, board: TaskBoard) -> None:
    task = await chore(scenario, board)
    heard: list[TaskChange] = []

    async def listener(task: Task, change: TaskChange, interactive: bool) -> None:
        heard.append(change)

    board.change_listeners.append(listener)
    board.retitle(task.id, "Robot")
    board.set_importance(task.id, "high")
    board.set_off_displays(task.id, True)
    board.from_elsewhere(task.id)
    board.close(task.id)
    now = board.get(task.id)
    assert (now.title, now.importance, now.off_displays, now.created_by, now.status) == (
        "Robot", "high", True, None, "done",
    )  # fmt: skip
    assert heard == []


def test_a_message_that_is_no_tasks() -> None:
    assert nudged_task({"dedupe_key": "task-12-ab12"}) == 12
    for key in (None, "", "morning-3-2026-10-21", "task-12", "task-x-1"):
        assert nudged_task({"dedupe_key": key}) is None
