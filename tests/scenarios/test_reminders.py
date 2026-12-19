"""C2c: reminders by importance; the end of the day; more specific when overdue.

The clock starts on Wednesday 21 October 2026, 09:00. Erin's quiet hours start at 21:30, so
her end-of-day message comes from 19:30; her husband's start at 23:00 (from 21:00)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from tests.scenarios.harness import Scenario
from themi import clock
from themi.ai.types import ToolResult
from themi.core import keys
from themi.standard.reminders import Reminders
from themi.standard.repeat import parse
from themi.standard.tasks import Task, TaskBoard

WED = date(2026, 10, 21)
PACIFIC = ZoneInfo("America/Los_Angeles")


def board(scenario: Scenario) -> TaskBoard:
    assert scenario.app.services.maybe(keys.taskboard) is not None
    return scenario.app.services.get(keys.taskboard)


async def task(
    scenario: Scenario, title: str, due: date | None, importance: str = "normal", **kw: Any
) -> Task:
    erin = scenario.member("Erin")
    made = await board(scenario).create(erin, title, "errand", 2, due, assignee=erin, **kw)
    scenario.app.db.execute("UPDATE tasks SET importance = ? WHERE id = ?", (importance, made.id))
    return board(scenario).get(made.id)


def texts(scenario: Scenario, start: str) -> list[str]:
    """Messages (sent or waiting) that begin with `start`."""
    rows = scenario.app.db.query("SELECT text FROM outbox ORDER BY id")
    return [r["text"] for r in rows if r["text"].startswith(start)]


async def at(scenario: Scenario, day: date, hour: int, minute: int = 0) -> None:
    """Move the clock to that local time and run the reminder jobs, as the scheduler would."""
    target = clock.now().replace(
        year=day.year, month=day.month, day=day.day, hour=hour, minute=minute
    )
    clock.advance(target - clock.now())
    await scenario.run_periodic("tasks.day_end")
    await scenario.run_periodic("tasks.overdue")


async def test_the_end_of_the_day_lists_whats_still_open(scenario: Scenario) -> None:
    await task(scenario, "Book the dentist", WED)
    await task(scenario, "Water the plants", WED, importance="low")  # left out
    await task(scenario, "Pay the water bill", WED + timedelta(days=1))  # not today's
    done = await task(scenario, "Call the vet", WED)
    await board(scenario).complete(done.id, scenario.member("Erin"))

    await at(scenario, WED, 19, 0)
    assert texts(scenario, "Still open today") == []
    await at(scenario, WED, 19, 31)
    assert texts(scenario, "Still open today") == [
        "Still open today: Book the dentist. Done any of them already? Tomorrow's fine too."
    ]
    await at(scenario, WED, 20, 0)
    assert len(texts(scenario, "Still open today")) == 1  # once a day
    assert not any(  # nothing of his was open
        r["member_id"] == scenario.member("Husband").id
        for r in scenario.app.db.query("SELECT member_id FROM outbox WHERE text LIKE 'Still%'")
    )


async def test_the_end_of_the_day_list_is_as_it_stands_when_it_goes(scenario: Scenario) -> None:
    """Bug #99 ("why does it think cycle the laundry isn't done right after saying it was?"):
    the list was written at 7:36 pm and held until 9:15; the laundry was done at 9:05, and
    the list went out as written."""
    erin = scenario.member("Erin")
    laundry = await task(scenario, "Cycle the laundry", WED)
    await task(scenario, "Book the dentist", WED)
    scenario.app.outbox.pauses.pause(erin, "tasks", datetime(2026, 10, 21, 21, 15, tzinfo=PACIFIC))
    await at(scenario, WED, 19, 36)
    await at(scenario, WED, 21, 5)
    await board(scenario).complete(laundry.id, erin)
    await at(scenario, WED, 21, 16)
    await scenario.app.outbox.flush()
    sent = [t for t in scenario.inbox("Erin") if t.startswith("Still open today")]
    assert sent == [
        "Still open today: Book the dentist. Done any of them already? Tomorrow's fine too."
    ]


async def test_the_end_of_the_day_list_can_be_ticked_off(scenario: Scenario) -> None:
    """Bug #107 ("it didn't give an option to mark them as done"): the list asks "Done any
    of them already?" with no buttons to say so."""
    dentist = await task(scenario, "Book the dentist", WED, nudge=False)
    vet = await task(scenario, "Call the vet", WED, nudge=False)
    await at(scenario, WED, 19, 31)
    await scenario.app.outbox.flush()
    assert scenario.last_buttons("Erin") == ["✓ Book the dentist", "✓ Call the vet"]

    await scenario.tap("Erin", "✓ Call the vet")
    assert board(scenario).get(vet.id).status == "done"
    edited = scenario.edits("Erin")[-1]
    assert edited["text"].startswith("Marked done: Call the vet.")
    assert edited["text"].endswith(
        "Still open today: Book the dentist. Done any of them already? Tomorrow's fine too."
    )
    keyboard = edited["reply_markup"]["inline_keyboard"]
    assert [b["text"] for row in keyboard for b in row] == ["✓ Book the dentist"]

    await scenario.tap("Erin", "✓ Book the dentist")
    assert board(scenario).get(dentist.id).status == "done"
    last = scenario.edits("Erin")[-1]["text"]
    assert last.startswith("Marked done: Book the dentist.")
    assert last.endswith("Today's list: all done.")


async def test_a_held_end_of_the_day_list_has_buttons_for_whats_left(
    scenario: Scenario,
) -> None:
    erin = scenario.member("Erin")
    laundry = await task(scenario, "Cycle the laundry", WED)
    await task(scenario, "Book the dentist", WED)
    scenario.app.outbox.pauses.pause(erin, "tasks", datetime(2026, 10, 21, 21, 15, tzinfo=PACIFIC))
    await at(scenario, WED, 19, 36)
    await board(scenario).complete(laundry.id, erin)
    await at(scenario, WED, 21, 16)
    await scenario.app.outbox.flush()
    assert scenario.last_buttons("Erin") == ["✓ Book the dentist"]


async def test_an_end_of_the_day_list_with_nothing_left_isnt_sent(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    laundry = await task(scenario, "Cycle the laundry", WED)
    scenario.app.outbox.pauses.pause(erin, "tasks", datetime(2026, 10, 21, 21, 15, tzinfo=PACIFIC))
    await at(scenario, WED, 19, 36)
    await board(scenario).complete(laundry.id, erin)
    await at(scenario, WED, 21, 16)
    await scenario.app.outbox.flush()
    assert not any(t.startswith("Still open today") for t in scenario.inbox("Erin"))


async def test_overdue_reminders_get_more_specific(scenario: Scenario) -> None:
    await task(
        scenario,
        "Clean the kitchen",
        WED,
        steps=["(Optional/Bonus) Spray the counters", "Do the dishes", "Wipe the table"],
    )
    await at(scenario, WED + timedelta(days=1), 10)  # Thursday
    (first,) = texts(scenario, "Overdue: Clean the kitchen")
    assert first.startswith("Overdue: Clean the kitchen, due yesterday.\n\n")
    await at(scenario, WED + timedelta(days=2), 10)  # Friday: normal is every other day
    assert len(texts(scenario, "Overdue: Clean the kitchen")) == 1
    await at(scenario, WED + timedelta(days=3), 10)  # Saturday
    second = texts(scenario, "Overdue: Clean the kitchen")[-1]
    assert second.startswith(
        "Overdue: Clean the kitchen, due Wednesday. The smallest version: Do the dishes.\n\n"
    )
    await at(scenario, WED + timedelta(days=5), 10)  # Monday
    third = texts(scenario, "Overdue: Clean the kitchen")[-1]
    assert "The smallest version: Do the dishes." in third
    assert "looks lighter, if that helps" in third or "good moment, if that helps" in third
    assert "I can move it, or ask Husband to take it." in third
    assert all("Done already, or later?" in t for t in (first, second, third))


async def test_importance_sets_the_rhythm(scenario: Scenario) -> None:
    await task(scenario, "Give Mimi her pill", WED, importance="high")
    photos = await task(scenario, "Sort the photos", WED, importance="low")
    for days in range(1, 9):
        await at(scenario, WED + timedelta(days=days), 10)
    assert len(texts(scenario, "Overdue: Give Mimi her pill")) == 8  # every day
    raised = scenario.app.db.scalar(
        "SELECT overdue_reminders FROM tasks WHERE id = ?", (photos.id,)
    )
    assert raised == 2  # weekly
    # Both waited behind Mimi's, so the second took the first's place (bug #49).
    assert len(texts(scenario, "Overdue: Sort the photos")) == 1


async def test_chores_that_roll_on_arent_raised_as_overdue(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    bins = await board(scenario).create(erin, "Take out the bins", "physical", 1, assignee=erin)
    await board(scenario).set_schedule(bins.id, erin, repeat=parse("every Wednesday", WED))
    await at(scenario, WED + timedelta(days=1), 10)
    assert texts(scenario, "Overdue: Take out the bins") == []


async def test_saying_it_matters_sets_the_importance(scenario: Scenario) -> None:
    pill = await task(scenario, "Give Mimi her pill", WED)
    scenario.primary.queue_tool_call(
        "set_task_importance", {"task_id": pill.id, "importance": "high"}
    )
    scenario.primary.queue_text("Got it, that one comes first.")
    await scenario.say("Erin", "Mimi's pill really matters")
    assert board(scenario).get(pill.id).importance == "high"


async def test_extra_reminders_for_an_event_arent_tasks(scenario: Scenario) -> None:
    """Bug #93 ("event reminders are not tasks"): "extra reminders for the tutoring at 2pm
    and 3pm" became two tasks, each asking "Done already, or later?" and needing a tap."""
    for hour in ("14:00", "15:00"):
        scenario.primary.queue_tool_call(
            "add_reminder", {"text": "Tutoring at 4 pm", "date": "2026-10-22", "time": hour}
        )
    scenario.primary.queue_text("Reminders set for 2 and 3 pm tomorrow.")
    await scenario.say("Erin", "Can you add extra reminders for the tutoring at 2pm and 3pm?")
    assert "Thu 22 Oct, 3 pm" in last_result(scenario)
    assert not scenario.app.db.scalar("SELECT COUNT(*) FROM tasks")

    assert not await scenario.advance(hours=28, minutes=59)  # Thu 13:59
    before = len(scenario.telegram.calls("sendMessage"))
    assert await scenario.advance(minutes=2) == ["Reminder: Tutoring at 4 pm"]
    assert "reply_markup" not in scenario.telegram.calls("sendMessage")[before]  # no buttons
    assert await scenario.advance(hours=1) == ["Reminder: Tutoring at 4 pm"]

    scenario.primary.queue_tool_call(
        "add_reminder", {"text": "Tutoring", "date": "2026-10-22", "time": "09:00"}
    )
    scenario.primary.queue_text("That time has passed.")
    await scenario.say("Erin", "and one at 9am")
    assert "has passed" in last_result(scenario)


def last_result(scenario: Scenario) -> str:
    results = [
        block
        for message in scenario.primary.last_request.messages
        for block in message.content
        if isinstance(block, ToolResult)
    ]
    return results[-1].content


async def test_a_task_for_another_day_doesnt_keep_saying_today(scenario: Scenario) -> None:
    """Bug #95: "Tomorrow, remind me to send the invoice from the tutoring session today"
    became that title, read back as a bare line; Erin had to ask for the session's name
    and date in it."""
    made = {"kind": "errand", "effort": 1, "due_date": "2026-10-22", "due_time": ""}
    made |= {"from_time": "", "assign_to": "me", "steps": [], "check_in": False}
    title = "Send the invoice from the tutoring session today"
    scenario.primary.queue_tool_call(
        "create_task", {"title": title, **made, "importance": "normal"}
    )
    scenario.primary.queue_text("Added for tomorrow.")
    await scenario.say(
        "Erin", "Tomorrow, remind me to send the invoice from the tutoring session today"
    )
    result = last_result(scenario)
    assert "due Thu 22 Oct" in result
    assert 'says "today"' in result and "update_task" in result


# ----- F43c (bug #209): a shared task's nudge offers the other person, not you ------------


def unreachable(scenario: Scenario, name: str) -> None:
    """No channel Themi can write to them on (CR20b's `reachable`)."""
    scenario.app.db.execute(
        "DELETE FROM member_identities WHERE member_id = ?", (scenario.member(name).id,)
    )


def texts_to(scenario: Scenario, name: str, start: str) -> list[str]:
    """Messages (sent or waiting) to `name` that begin with `start`."""
    rows = scenario.app.db.query(
        "SELECT text FROM outbox WHERE member_id = ? ORDER BY id", (scenario.member(name).id,)
    )
    return [r["text"] for r in rows if r["text"].startswith(start)]


async def test_a_shared_tasks_nudge_never_offers_you_to_yourself(scenario: Scenario) -> None:
    """Task 84 on the Pi: shared, its assignee Erin; Michael was told to ask Michael."""
    made = await task(scenario, "Vacuum maintenance", WED)
    await board(scenario).make_either(made.id)
    for days in (1, 3, 5):  # the third round says who could take it
        await at(scenario, WED + timedelta(days=days), 10)
    his = texts_to(scenario, "Husband", "Overdue: Vacuum maintenance")[-1]
    hers = texts_to(scenario, "Erin", "Overdue: Vacuum maintenance")[-1]
    assert "I can move it, or ask Erin to take it." in his
    assert "ask Husband" not in his
    assert "I can move it, or ask Husband to take it." in hers
    assert "ask Erin" not in hers


async def test_each_gets_their_own_lighter_moment(scenario: Scenario) -> None:
    made = await task(scenario, "Vacuum maintenance", WED)
    await board(scenario).make_either(made.id)
    reminders = scenario.app.services.get(Reminders)
    husband, erin = scenario.member("Husband"), scenario.member("Erin")
    task_now = board(scenario).get(made.id)
    today = WED + timedelta(days=5)
    assert reminders._lead(task_now, 3, today, husband) != reminders._lead(task_now, 3, today, erin)
    assert reminders._lighter_moment(husband) in reminders._lead(task_now, 3, today, husband)


async def test_with_the_other_unreachable_its_only_move_it(scenario: Scenario) -> None:
    made = await task(scenario, "Vacuum maintenance", WED)
    await board(scenario).make_either(made.id)
    unreachable(scenario, "Erin")
    for days in (1, 3, 5):
        await at(scenario, WED + timedelta(days=days), 10)
    his = texts_to(scenario, "Husband", "Overdue: Vacuum maintenance")[-1]
    assert "I can move it." in his
    assert "to take it" not in his


async def test_a_reminder_inside_a_busy_time_goes_at_its_time(scenario: Scenario) -> None:
    """F50a (bug #231): "remind me to call ... at 10 tomorrow", with a 9-5 weekday busy time,
    was held until 5 pm, past its expiry, and never came."""
    from datetime import time

    from themi.accounts import SYSTEM, BusyTime

    husband = scenario.member("Husband")
    scenario.app.store.update_settings(
        SYSTEM, husband.id, busy_times=[BusyTime((0, 1, 2, 3, 4), time(9), time(17))]
    )
    await scenario.advance(hours=12, minutes=35)  # Wed 9:35 pm
    scenario.primary.queue_tool_call(
        "add_reminder", {"text": "Call 650-723-5001", "date": "2026-10-22", "time": "10:00"}
    )
    scenario.primary.queue_text("I'll remind you at 10 tomorrow.")
    await scenario.say("Husband", "remind me to call 650-723-5001 at 10 tomorrow")
    assert not await scenario.advance(hours=12, minutes=24)  # Thu 9:59 am
    assert await scenario.advance(minutes=1) == ["Reminder: Call 650-723-5001"]


async def test_a_job_with_no_time_is_a_task_not_a_reminder(scenario: Scenario) -> None:
    """EV1: "Remind me to call the vet tomorrow" became a message at a made-up 9 am, with
    nothing to tick off."""
    args = {"text": "Call the vet", "date": "2026-10-22", "time": "09:00", "also": False}
    scenario.primary.queue_tool_call("add_reminder", args)
    scenario.primary.queue_text("I'll make it a task.")
    await scenario.say("Erin", "Remind me to call the vet tomorrow")
    result = str(scenario.primary.last_request.messages[-1].content)
    assert "create_task" in result and "no time" in result
    assert not texts(scenario, "Reminder: Call the vet")

    scenario.primary.queue_tool_call("add_reminder", args)
    scenario.primary.queue_text("Set for 9.")
    await scenario.say("Erin", "Remind me to call the vet tomorrow morning")
    assert len(texts(scenario, "Reminder: Call the vet")) == 1
