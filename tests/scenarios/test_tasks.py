"""Plan scenario 1: a draining note sends the next task to the partner with more room."""

from __future__ import annotations

from datetime import date

from tests.scenarios.harness import Scenario
from themi.ai.types import ToolResult
from themi.core import keys
from themi.standard.praise import TasksPreferences


async def test_erins_draining_note_routes_the_next_task_to_her_husband(
    scenario: Scenario,
) -> None:
    scenario.primary.queue_tool_calls(
        [
            ("log_energy_note", {"effect": -3, "note": "the call with the bank drained her"}, None),
            (
                "create_task",
                {
                    "title": "text the plumber back",
                    "kind": "text",
                    "effort": 2,
                    "due_date": "",
                    "assign_to": "anyone",
                    "steps": [],
                    "check_in": False,
                    "importance": "normal",
                    "due_time": "",
                    "from_time": "",
                },
                None,
            ),
        ]
    )
    scenario.primary.queue_text(
        "That sounds like a lot. Husband has a bit more room today, so the plumber is his."
    )
    replies = await scenario.say(
        "Erin", "That call with the bank wiped me out. Can someone text the plumber back?"
    )

    assert replies == [  # CV2: the reply opens with where the task went
        "For Husband: text the plumber back (no date).\n\n"
        "That sounds like a lot. Husband has a bit more room today, so the plumber is his."
    ]
    assert not any(ch.isdigit() for reply in replies for ch in reply)  # no score, ever

    # The model was told who and why, in words.
    tool_results = [
        block.content
        for message in scenario.primary.last_request.messages
        for block in message.content
        if isinstance(block, ToolResult)
    ]
    assert any("assigned to Husband" in r and "more room" in r for r in tool_results)

    task = scenario.app.db.one("SELECT * FROM tasks")
    assert task is not None
    assert task["assignee"] == scenario.member("Husband").id
    assert task["default_owner"] == scenario.member("Erin").id
    assert "Husband seems to have more room" in task["assign_reason"]

    # He gets a two-option nudge at a good moment; Erin gets nothing about it.
    await scenario.advance(hours=10)
    nudge = [t for t in scenario.inbox("Husband") if "text the plumber back" in t]
    assert len(nudge) == 1
    assert scenario.last_buttons("Husband") == ["Done", "Later"]
    assert not any("Done already" in t for t in scenario.inbox("Erin"))

    await scenario.tap("Husband", "Done")
    task = scenario.app.db.one("SELECT status FROM tasks")
    assert task == {"status": "done"}
    assert "Marked done" in scenario.edits("Husband")[-1]["text"]


async def test_later_brings_a_task_back(scenario: Scenario) -> None:
    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    erin = scenario.member("Erin")
    task = await board.create(erin, "Book the dentist", "errand", 1)
    await scenario.advance(hours=10)
    assert any("Book the dentist" in t for t in scenario.inbox("Erin"))

    await scenario.tap("Erin", "Later")
    assert board.get(task.id).status == "snoozed"
    sent_before = len(scenario.inbox("Erin"))

    await scenario.advance(hours=4, minutes=1)
    assert await scenario.run_periodic("tasks.resurface") == 1
    await scenario.advance(hours=10)
    assert board.get(task.id).status == "open"
    assert any("Book the dentist" in t for t in scenario.inbox("Erin")[sent_before:])


def drained_erin_then(title: str, kind: str, assign_to: str) -> list:
    """Erin is worn out, so matching alone would hand her usual tasks to her husband."""
    return [
        ("log_energy_note", {"effect": -3, "note": "the call with the bank drained her"}, None),
        (
            "create_task",
            {
                "title": title,
                "kind": kind,
                "effort": 2,
                "due_date": "",
                "assign_to": assign_to,
                "steps": [],
                "check_in": False,
                "importance": "normal",
                "due_time": "",
                "from_time": "",
            },
            None,
        ),
    ]


def task_results(scenario: Scenario) -> list[str]:
    return [
        block.content
        for message in scenario.primary.last_request.messages
        for block in message.content
        if isinstance(block, ToolResult) and block.content.startswith(("Task", "Not created"))
    ]


async def test_a_task_someone_takes_on_stays_theirs(scenario: Scenario) -> None:
    """Feedback bug #2: "I want to process the cardboard" went to the partner."""
    scenario.primary.queue_tool_calls(drained_erin_then("text the plumber back", "text", "me"))
    scenario.primary.queue_text("On your list.")
    await scenario.say("Erin", "I'm wiped, but I'll text the plumber back later")

    task = scenario.app.db.one("SELECT * FROM tasks")
    assert task is not None
    assert task["assignee"] == scenario.member("Erin").id
    assert task["assign_reason"] == "Erin said they'd do it."
    (result,) = task_results(scenario)
    assert "assigned to Erin (the person asking)" in result
    # She's worn out, so the nudge may wait for a better moment; it's hers, in her words.
    (nudge,) = scenario.app.db.query(
        "SELECT member_id, text FROM outbox WHERE kind = 'task' AND text LIKE '%plumber%'"
    )
    assert nudge["member_id"] == scenario.member("Erin").id
    assert nudge["text"].startswith("To do: text the plumber back. Done already")


async def test_a_task_for_a_named_person_says_who_added_it(scenario: Scenario) -> None:
    scenario.primary.queue_tool_calls(
        drained_erin_then("pick up the dry cleaning", "errand", "husband")
    )
    scenario.primary.queue_text("Passed to him.")
    await scenario.say("Erin", "can you ask Husband to pick up the dry cleaning?")

    task = scenario.app.db.one("SELECT * FROM tasks")
    assert task is not None and task["assignee"] == scenario.member("Husband").id
    assert task["assign_reason"] == "Erin asked for Husband to do it."
    (result,) = task_results(scenario)
    assert "assigned to Husband" in result and "Let Erin know it went to Husband." in result
    await scenario.advance(hours=10)
    assert any(
        t.startswith("To do: pick up the dry cleaning (Erin added this for you).")
        for t in scenario.inbox("Husband")
    )


async def test_an_unknown_name_is_refused(scenario: Scenario) -> None:
    scenario.primary.queue_tool_calls(drained_erin_then("water the plants", "physical", "Bob"))
    scenario.primary.queue_text("Who's Bob?")
    await scenario.say("Erin", "Bob should water the plants")
    (result,) = task_results(scenario)
    assert result.startswith("Not created:") and "Bob" in result
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM tasks") == 0


async def test_matching_still_hands_off_tasks_for_anyone(scenario: Scenario) -> None:
    scenario.primary.queue_tool_calls(drained_erin_then("text the plumber back", "text", "anyone"))
    scenario.primary.queue_text("Husband has it.")
    await scenario.say("Erin", "can someone text the plumber back?")
    task = scenario.app.db.one("SELECT * FROM tasks")
    assert task is not None and task["assignee"] == scenario.member("Husband").id
    await scenario.advance(hours=10)
    assert any("(Erin added this for you)" in t for t in scenario.inbox("Husband"))


async def test_your_own_new_task_isnt_nudged_straight_away(scenario: Scenario) -> None:
    """Erin's rule 2 was a workaround for this: adding a task in chat got an instant
    "Done already, or later?" about the thing she'd just said."""
    scenario.primary.queue_tool_call(
        "create_task",
        {
            "title": "clean the upstairs bathroom",
            "kind": "physical",
            "effort": 3,
            "due_date": "",
            "assign_to": "me",
            "steps": [],
            "check_in": False,
            "importance": "normal",
            "due_time": "",
            "from_time": "",
        },
    )
    scenario.primary.queue_text("Added to your list.")
    assert await scenario.say("Erin", "add cleaning the upstairs bathroom") == [
        "On your list: clean the upstairs bathroom (no date)."  # CV2, in place of "Added…"
    ]
    saw = len(scenario.inbox("Erin"))
    await scenario.advance(hours=3, minutes=59)  # 12:59, added at 09:00
    assert not any("upstairs bathroom" in t for t in scenario.inbox("Erin")[saw:])
    await scenario.advance(minutes=2)  # 13:01
    nudges = [t for t in scenario.inbox("Erin")[saw:] if "upstairs bathroom" in t]
    assert len(nudges) == 1 and nudges[0].startswith("To do: clean the upstairs")


async def test_a_task_for_someone_else_still_reaches_them_promptly(scenario: Scenario) -> None:
    scenario.primary.queue_tool_call(
        "create_task",
        {
            "title": "pick up the dry cleaning",
            "kind": "errand",
            "effort": 1,
            "due_date": "",
            "assign_to": "Husband",
            "steps": [],
            "check_in": False,
            "importance": "normal",
            "due_time": "",
            "from_time": "",
        },
    )
    scenario.primary.queue_text("Passed to him.")
    await scenario.say("Erin", "can Husband pick up the dry cleaning?")
    await scenario.advance(minutes=30)
    assert any("dry cleaning" in t for t in scenario.inbox("Husband"))


async def test_a_task_due_today_says_so(scenario: Scenario) -> None:
    """Erin's rule 6 asked for this; rules can't change nudge wording, so it's built in."""
    from datetime import date

    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    await board.create(erin, "Book the dentist", "errand", 1, date(2026, 10, 21))  # today
    await board.create(erin, "Return the library books", "errand", 1, date(2026, 10, 30))
    await board.create(erin, "Call the plumber", "call", 2, date(2026, 10, 21))  # his, from her
    await scenario.advance(hours=1)
    inbox = scenario.inbox("Erin")
    assert "Due today: Book the dentist. Done already, or later?" in inbox
    assert not any("library books" in t for t in inbox)  # not until it's due (bug #14)
    assert any(
        t.startswith("Due today: Call the plumber (Erin added this for you).")
        for t in scenario.inbox("Husband")
    )
    assert husband.id != erin.id


async def test_due_today_is_judged_when_the_nudge_goes_out(scenario: Scenario) -> None:
    from datetime import date

    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    await scenario.advance(hours=13)  # 22:00 Wednesday: Erin's quiet hours
    await board.create(scenario.member("Erin"), "Book the dentist", "errand", 1, date(2026, 10, 22))
    await scenario.advance(hours=10, minutes=1)  # 08:01 Thursday, the due date
    assert "Due today: Book the dentist. Done already, or later?" in scenario.inbox("Erin")


async def test_a_task_for_later_today_waits_for_its_time(scenario: Scenario) -> None:
    """Bug #14: "Today at around 2, remind me to answer the tutoring email" was asked
    about straight away. The clock starts on Wednesday 21 October at 09:00."""
    scenario.primary.queue_tool_call(
        "create_task",
        {
            "title": "Answer the tutoring email",
            "kind": "text",
            "effort": 1,
            "due_date": "2026-10-21",
            "due_time": "14:00",
            "from_time": "",
            "assign_to": "me",
            "steps": [],
            "check_in": False,
            "importance": "normal",
        },
    )
    scenario.primary.queue_text("I'll remind you at 2.")
    await scenario.say("Erin", "Today around 2, remind me to answer the tutoring email")
    await scenario.advance(hours=4, minutes=59)  # 13:59
    assert not any("tutoring" in t for t in scenario.inbox("Erin")[1:])
    await scenario.advance(minutes=2)  # 14:01
    assert any(t.startswith("Due today: Answer the tutoring email") for t in scenario.inbox("Erin"))


async def test_a_task_isnt_prompted_before_its_day(scenario: Scenario) -> None:
    """Bug #14: "do not prompt tasks until they're due"."""
    from datetime import date

    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    erin = scenario.member("Erin")
    await board.create(erin, "Return the library books", "errand", 1, date(2026, 10, 23))
    for _ in range(46):  # hour by hour to Thursday 23:00
        await scenario.advance(hours=1)
    assert not any("library" in t for t in scenario.inbox("Erin"))
    for _ in range(10):  # Friday 09:00
        await scenario.advance(hours=1)
    assert any(t.startswith("Due today: Return the library books") for t in scenario.inbox("Erin"))


async def test_task_nudges_come_one_at_a_time(scenario: Scenario) -> None:
    """Idea #11: "only prompt one task at a time". Four nudges had landed together at 08:00."""
    from datetime import date

    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    erin = scenario.member("Erin")
    today = date(2026, 10, 21)
    for title in ("Book the dentist", "Return the books", "Call the vet"):
        await board.create(erin, title, "errand", 1, today, assignee=erin)

    def nudged() -> list[str]:
        return [t for t in scenario.inbox("Erin") if t.startswith("Due today:")]

    assert len(nudged()) == 1
    await scenario.tap("Erin", "Done")  # answered: the next one may come
    await scenario.advance(minutes=1)
    assert len(nudged()) == 2
    await scenario.advance(hours=1)  # not answered yet: the third waits
    assert len(nudged()) == 2
    await scenario.advance(hours=1, minutes=1)  # two hours unanswered: it comes anyway
    assert len(nudged()) == 3


async def test_put_off_until_a_time_waits_for_that_time(scenario: Scenario) -> None:
    """Idea #18: "I'll do it tonight around 9" was snoozed for four hours, so the nudge came
    back at 7:32, and Themi had said "set for tonight at 9"."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from themi import clock

    pacific = ZoneInfo("America/Los_Angeles")
    erin = scenario.member("Erin")
    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    task = await board.create(
        erin, "Mimi pill", "physical", 1, date(2026, 10, 21), assignee=erin, nudge=False
    )
    scenario.primary.queue_tool_call(
        "snooze_task", {"task_id": task.id, "until": "21:00", "day": ""}
    )
    scenario.primary.queue_text("Okay, at 9.")
    await scenario.say("Erin", "I'll do it tonight around 9")
    assert "waits until 9 pm" in str(scenario.primary.last_request.messages[-1].content[0])

    def pill_nudges() -> list[str]:
        return [t for t in scenario.inbox("Erin") if t.startswith("Due today: Mimi pill")]

    for hour in (13, 17, 19):
        clock.advance(datetime(2026, 10, 21, hour, 32, tzinfo=pacific) - clock.now())
        await scenario.run_periodic("tasks.resurface")
        await scenario.run_periodic("tasks.day_end")
        await scenario.app.outbox.flush()
    assert pill_nudges() == []
    assert not any("Mimi pill" in t for t in scenario.inbox("Erin") if t.startswith("Still open"))
    clock.advance(datetime(2026, 10, 21, 21, 1, tzinfo=pacific) - clock.now())
    await scenario.run_periodic("tasks.resurface")
    await scenario.app.outbox.flush()
    assert len(pill_nudges()) == 1


async def test_put_off_without_a_time_is_a_few_hours(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    task = await board.create(erin, "Mimi pill", "physical", 1, assignee=erin, nudge=False)
    scenario.primary.queue_tool_call("snooze_task", {"task_id": task.id, "until": "", "day": ""})
    scenario.primary.queue_text("Later then.")
    await scenario.say("Erin", "later")
    assert board.get(task.id).status == "snoozed"


async def test_one_of_us_goes_on_both_lists_and_urgent_is_high(scenario: Scenario) -> None:
    """Bug #26: "make one of us assemble a grocery order" was Erin's alone, and "urgent"
    was lost."""
    scenario.primary.queue_tool_call(
        "create_task",
        {
            "title": "Assemble the grocery order",
            "kind": "errand",
            "effort": 2,
            "due_date": "2026-10-21",
            "due_time": "",
            "from_time": "",
            "assign_to": "both",
            "steps": [],
            "check_in": False,
            "importance": "high",
        },
    )
    scenario.primary.queue_text("It's on both your lists.")
    await scenario.say("Erin", "Urgent: one of us needs to assemble a grocery order today")
    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    (task,) = [t for t in board.open_for(scenario.member("Erin")) if t.title.startswith("Assemble")]
    assert (task.either, task.shared, task.importance) == (True, True, "high")
    assert any(t.id == task.id for t in board.open_for(scenario.member("Husband")))
    await scenario.app.outbox.flush()
    for name in ("Erin", "Husband"):  # both are asked; whoever does it closes it
        assert any("Assemble the grocery order" in t for t in scenario.inbox(name)), name


async def test_making_a_task_both_of_ours_asks_each_once(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    task = await board.create(
        erin, "Assemble grocery order", "errand", 2, date(2026, 10, 22), assignee=erin
    )
    await board.make_either(task.id)
    rows = scenario.app.db.query(
        "SELECT member_id FROM outbox WHERE status = 'queued' AND dedupe_key LIKE ?",
        (f"task-{task.id}-%",),
    )
    assert sorted(r["member_id"] for r in rows) == sorted(
        [erin.id, scenario.member("Husband").id]
    )  # her nudge from before was taken back, not doubled


def _task_edits(scenario: Scenario, name: str) -> list[tuple[str, bool]]:
    return [
        (e["text"], bool(e.get("reply_markup", {}).get("inline_keyboard")))
        for e in scenario.edits(name)
    ]


async def test_done_somewhere_else_the_nudge_stops_asking(scenario: Scenario) -> None:
    """Bug #40: the run was ticked on the wall, but the 2 pm check-in kept its Done and Later
    buttons, so it looked like Themi was still asking."""
    from datetime import date

    from themi.standard.repeat import parse

    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    erin = scenario.member("Erin")
    dentist = await board.create(erin, "Book the dentist", "errand", 1, date(2026, 10, 21))
    await scenario.advance(hours=1)
    assert "Due today: Book the dentist. Done already, or later?" in scenario.inbox("Erin")
    await board.complete(dentist.id, erin)  # on the wall, say

    run = await board.create(
        erin, "Go for a run", "physical", 2, assignee=erin, check_in=True, nudge=False
    )
    await board.set_schedule(run.id, erin, repeat=parse("every day", date(2026, 10, 21)))
    await scenario.advance(hours=1)
    assert any(t.startswith("Check-in: Go for a run") for t in scenario.inbox("Erin"))
    await board.complete(run.id, erin)
    assert _task_edits(scenario, "Erin") == [
        ("Marked done: Book the dentist. Thank you.", False),
        ("Marked done: Go for a run. Thank you.", False),
    ]


async def test_tapping_done_edits_that_message_once(scenario: Scenario) -> None:
    from datetime import date

    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    await board.create(scenario.member("Erin"), "Book the dentist", "errand", 1, date(2026, 10, 21))
    await scenario.advance(hours=1)
    await scenario.tap("Erin", "Done")
    ((text, buttons),) = _task_edits(scenario, "Erin")
    assert not buttons and _praised(text, "Book the dentist")


def _praised(text: str, title: str) -> bool:
    """F19b (Erin's idea #102): "Marked done: X." and a short warm word from the set."""
    from themi.standard.praise import PRAISE

    return any(text == f"Marked done: {title}. {word}" for word in PRAISE)


async def test_done_in_chat_says_a_warm_word_and_the_wall_doesnt(scenario: Scenario) -> None:
    """F19b: "when a user completes a task, Themi should send a confirmation message along
    with a brief 'good job!'". Done on the wall, nothing new is said."""
    from datetime import date

    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    erin = scenario.member("Erin")
    vet = await board.create(erin, "Call the vet", "call", 1, date(2026, 10, 21), nudge=False)
    scenario.primary.queue_tool_call("complete_task", {"task_id": vet.id})
    scenario.primary.queue_text("Done.")
    (reply,) = await scenario.say("Erin", "I called the vet")
    assert _praised(reply, "Call the vet")  # Themi says it itself (bug #112)
    bins = await board.create(erin, "Bring bins in", "errand", 1, date(2026, 10, 21))
    await scenario.advance(hours=1)
    assert await board.complete(bins.id, erin) == "Marked done: Bring bins in. Thank you."


async def test_the_warm_word_can_be_turned_off(scenario: Scenario) -> None:
    from datetime import date

    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    erin = scenario.member("Erin")
    scenario.app.store.save_preferences(erin, erin.id, TasksPreferences, done_praise=False)
    await board.create(erin, "Book the dentist", "errand", 1, date(2026, 10, 21))
    await scenario.advance(hours=1)
    await scenario.tap("Erin", "Done")
    assert _task_edits(scenario, "Erin") == [("Marked done: Book the dentist. Thank you.", False)]


async def test_a_reply_says_the_tasks_name_not_its_number(scenario: Scenario) -> None:
    # Bug #71: "Remove the refill water and food task" got "Task 50 is taken off the list."
    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    task = await board.create(scenario.member("Erin"), "Refill water and food bowls", "physical", 1)
    scenario.primary.queue_tool_call("cancel_task", {"task_id": task.id})
    scenario.primary.queue_text(f"Task {task.id} is taken off the list.")
    replies = await scenario.say("Erin", "Remove the refill water and food task")
    assert replies[-1] == '"Refill water and food bowls" is taken off the list.'


async def test_someone_else_is_the_other_partner(scenario: Scenario) -> None:
    # Eval energy-plumber: "Can someone else deal with texting the plumber?"
    scenario.primary.queue_tool_call(
        "create_task",
        {
            "title": "Text the plumber",
            "kind": "text",
            "effort": 1,
            "due_date": "",
            "assign_to": "someone else",
            "steps": [],
            "check_in": False,
            "importance": "normal",
            "due_time": "",
            "from_time": "",
        },
    )
    scenario.primary.queue_text("Passed on.")
    await scenario.say("Erin", "I'm exhausted. Can someone else deal with texting the plumber?")
    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    (task,) = board.open_for(scenario.member("Husband"))
    assert task.title == "Text the plumber"


async def test_a_text_isnt_a_phone_call(scenario: Scenario) -> None:
    # Eval task-text-plumber: "Can someone text the plumber back?" became a call script.
    scenario.primary.queue_tool_call(
        "draft_vendor_call",
        {"vendor": "the plumber", "objective": "Text back about Thursday", "details": ""},
    )
    scenario.primary.queue_text("Okay.")
    await scenario.say("Erin", "Can someone text the plumber back about Thursday?")
    assert "not a phone call" in str(scenario.primary.last_request.messages[-1])


async def test_having_the_partner_do_something_is_a_task_for_them(scenario: Scenario) -> None:
    # Bug #82: "Can you have Michael get the pacifier under the couch foot ottoman thing?"
    # got "Themi can't pass messages between people yet."
    scenario.primary.queue_tool_call(
        "create_task",
        {
            "title": "Get the pacifier from under the ottoman",
            "kind": "physical",
            "effort": 1,
            "due_date": "",
            "assign_to": "Husband",
            "steps": [],
            "check_in": False,
            "importance": "normal",
            "due_time": "",
            "from_time": "",
        },
    )
    scenario.primary.queue_text("Okay, that's with him now.")
    await scenario.say("Erin", "Can you have Husband get the pacifier under the ottoman?")
    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    (task,) = board.open_for(scenario.member("Husband"))
    assert task.title == "Get the pacifier from under the ottoman"
    assert "have the other partner do something" in scenario.primary.last_request.system


MADE = {"kind": "physical", "effort": 1, "due_date": "2026-10-21", "due_time": "21:00"}
MADE |= {"from_time": "", "steps": [], "check_in": False, "importance": "normal"}


async def test_one_of_us_is_said_as_both_lists(scenario: Scenario) -> None:
    """Bug #97: "have one of us cycle the laundry" was on both lists, but create_task's
    result said "assigned to Michael", so the reply said "I've put it on Michael's list"."""
    scenario.primary.queue_tool_call(
        "create_task", {"title": "Cycle the laundry", **MADE, "assign_to": "both"}
    )
    scenario.primary.queue_text(
        "Added: \"Cycle the laundry\", tonight at 9. I've put it on Husband's list."
    )
    replies = await scenario.say("Erin", "Remind one of us to cycle the laundry at 9 tonight")
    result = _last_result(scenario)
    assert "both lists" in result and "assigned to" not in result
    reply = replies[-1]
    assert "Husband's list" not in reply
    assert '"Cycle the laundry" is on both lists' in reply


async def test_a_handover_no_tool_made_isnt_claimed(scenario: Scenario) -> None:
    """Bug #97: "can you get Michael to unclog the vacuum tonight?" ran five task tools,
    none of which moved it, and the reply said "I've assigned it to Michael for tonight"."""
    erin = scenario.member("Erin")
    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    task = await board.create(
        erin, "Unclog the robot vacuum", "physical", 2, date(2026, 10, 21), assignee=erin
    )
    scenario.primary.queue_tool_call(
        "set_task_importance", {"task_id": task.id, "importance": "high"}
    )
    scenario.primary.queue_text(
        'Got it. I\'ve assigned "Unclog the robot vacuum" to Husband for tonight.'
    )
    replies = await scenario.say("Erin", "Can you get Husband to unclog the vacuum tonight?")
    reply = replies[-1]
    assert "assigned" not in reply
    assert '"Unclog the robot vacuum" is on Erin\'s list.' in reply
    assert reply.startswith("Got it.")  # the true part stays


async def test_a_handover_that_happened_is_said_as_it_was(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    task = await board.create(
        erin, "Unclog the robot vacuum", "physical", 2, date(2026, 10, 21), assignee=erin
    )
    scenario.primary.queue_tool_call(
        "update_task",
        {
            "task_id": task.id,
            "title": "",
            "steps": [],
            "clear_steps": False,
            "assign_to": "Husband",
        },
    )
    scenario.primary.queue_text('I\'ve given "Unclog the robot vacuum" to Husband for tonight.')
    replies = await scenario.say("Erin", "Can you get Husband to unclog the vacuum tonight?")
    assert replies[-1] == 'I\'ve given "Unclog the robot vacuum" to Husband for tonight.'
    assert board.get(task.id).assignee == scenario.member("Husband").id


async def test_a_name_in_a_title_isnt_a_handover(scenario: Scenario) -> None:
    made = {**MADE, "kind": "errand", "due_time": "", "assign_to": "me"}
    scenario.primary.queue_tool_call("create_task", {"title": "Buy a gift for Husband", **made})
    scenario.primary.queue_text('I\'ve added "Buy a gift for Husband" for tomorrow.')
    replies = await scenario.say("Erin", "Remind me to buy a gift for Husband tomorrow")
    assert replies[-1] == 'I\'ve added "Buy a gift for Husband" for tomorrow.'


def _last_result(scenario: Scenario) -> str:
    results = [
        block
        for message in scenario.primary.last_request.messages
        for block in message.content
        if isinstance(block, ToolResult)
    ]
    return results[-1].content


def _due_today(title: str, assign_to: str) -> dict:
    return {
        "title": title,
        "kind": "errand",
        "effort": 1,
        "due_date": "2026-10-21",
        "due_time": "",
        "from_time": "",
        "assign_to": assign_to,
        "steps": [],
        "check_in": False,
        "importance": "normal",
    }


async def test_your_own_task_due_today_isnt_asked_about_at_once(scenario: Scenario) -> None:
    """Bug #108: a task due today, said by the person who'll do it, got "Done already, or
    later?" the moment it was made. It waits four hours, as an undated one does."""
    scenario.primary.queue_tool_call("create_task", _due_today("Book the dentist", "me"))
    scenario.primary.queue_text("Added: book the dentist, today.")
    await scenario.say("Erin", "I need to book the dentist today")
    await scenario.advance(hours=3, minutes=59)
    assert not any("Done already" in t for t in scenario.inbox("Erin"))
    await scenario.advance(minutes=2)
    assert "Due today: Book the dentist. Done already, or later?" in scenario.inbox("Erin")


async def test_a_task_due_today_for_the_other_partner_goes_at_once(scenario: Scenario) -> None:
    """Bug #108's decision: the other partner hears about it from the card, so it still goes."""
    scenario.primary.queue_tool_call("create_task", _due_today("Call the plumber", "Husband"))
    scenario.primary.queue_text("Husband has it.")
    await scenario.say("Erin", "Have Husband call the plumber today")
    await scenario.advance(minutes=5)
    assert any(
        t.startswith("Due today: Call the plumber (Erin added this for you).")
        for t in scenario.inbox("Husband")
    )


async def test_a_renamed_task_is_nudged_by_its_new_name(scenario: Scenario) -> None:
    """F20c: "Put sheets back on bed" was renamed "Put sheets back on the bed" after its
    nudge was queued, and the nudge still had the old name."""
    board = scenario.app.services.maybe(keys.taskboard)
    assert board is not None
    erin = scenario.member("Erin")
    task = await board.create(erin, "Book dentist", "errand", 1, date(2026, 10, 22))
    await board.update(task.id, erin, title="Book the dentist", interactive=True)
    await scenario.advance(hours=25)
    nudges = [t for t in scenario.inbox("Erin") if "dentist" in t]
    assert nudges == ["Due today: Book the dentist. Done already, or later?"]
