"""F80h: the multi cases' state checks and their scoring, without a model."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from tests.evals.scoring import Case, format_summary, load_cases, score, summarise
from tests.evals.state import Event, OpenTask, Snapshot, state_parts, state_problems

TZ = ZoneInfo("America/Los_Angeles")
TODAY = date(2026, 10, 21)


def at(hhmm: str, day: date = TODAY) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime(day.year, day.month, day.day, h, m, tzinfo=TZ)


def event(title: str, start: str, end: str, day: date = TODAY, all_day: bool = False) -> Event:
    return Event(title, at(start, day), at(end, day), all_day)


def household() -> Snapshot:
    """After the 5 Dec Allie exchange done right, and the Mimi food one."""
    return Snapshot(
        TODAY,
        events=[event("Pick up ativan", "13:35", "13:50"),
                event("Pick up Allie", "14:00", "15:00")],
        tasks=[OpenTask("Buy Mimi food", "Husband", None),
               OpenTask("Call the vet", "Erin", TODAY + timedelta(days=1))],
        lists={"Things to Buy": ["AA batteries"]},
        groceries=["Oat milk"],
    )  # fmt: skip


ALLIE = {
    "events": [{"title": "allie", "start": "14:00"},
               {"title": "ativan", "start": "13:35", "end": "13:50"}],
    "order": [["ativan", "allie"]],
    "no_event": ["gas"],
    "no_duplicates": True,
}  # fmt: skip


def test_the_right_household_has_no_problems() -> None:
    assert state_problems(ALLIE, household()) == []
    spec = {
        "tasks": [{"title": "mimi food", "whose": "Husband"},
                  {"title": "vet", "whose": "Erin", "due": "tomorrow"}],
        "no_task": ["meow"],
        "lists": [{"list": "things to buy", "has": ["batteries"], "lacks": ["mimi"]},
                  {"list": "packing", "lacks": ["sunscreen"]}],  # no list: nothing on it
        "groceries": {"has": ["oat milk"], "lacks": ["eggs"]},
    }  # fmt: skip
    assert state_problems(spec, household()) == []
    assert state_parts(spec, household()) == "tasks ok, no_task ok, lists ok, groceries ok"


def test_bug_324_all_day_and_out_of_order_are_each_said() -> None:
    snap = household()
    snap.events[0] = event("Pick up ativan", "00:00", "00:00", all_day=True)
    assert state_problems(ALLIE, snap) == ["state: 'Pick up ativan' is all day"]
    snap.events[0] = event("Pick up ativan", "14:30", "14:45")
    problems = state_problems(ALLIE, snap)
    assert "state: 'Pick up ativan' starts 14:30, not 13:35" in problems
    assert "state: 'Pick up ativan' ends 14:45, after 'Pick up Allie' starts 14:00" in problems
    assert state_parts(ALLIE, snap) == "events ✗, no_event ok, order ✗, no_duplicates ok"


def test_gas_twice_and_wrong_owner_or_day() -> None:
    snap = household()
    snap.events.append(event("Gas", "13:20", "13:30"))
    snap.events.append(event("Pick up Allie", "14:00", "15:00"))
    problems = state_problems(ALLIE, snap)
    assert "state: an event with 'gas' shouldn't be there" in problems
    assert "state: two events 'Pick up Allie'" in problems
    spec = {"tasks": [{"title": "vet", "whose": "Husband", "due": "2026-10-23"},
                      {"title": "plumber"}]}  # fmt: skip
    assert state_problems(spec, snap) == [
        "state: 'vet' isn't Husband's",
        "state: 'vet' isn't due 2026-10-23",
        "state: no open task with 'plumber'",
    ]


def test_order_reads_the_calendar_already_there_and_a_missing_one() -> None:
    snap = Snapshot(TODAY, events=[event("Drop the kid at the in-laws", "14:00", "14:30")],
                    calendar=[event("Dentist", "15:00", "16:00")])  # fmt: skip
    assert state_problems({"order": [["kid", "dentist"]]}, snap) == []
    assert state_problems({"order": [["kid", "soccer"]]}, snap) == [
        "state: can't order 'kid' before 'soccer': one is missing"
    ]


def test_list_items_twice_and_a_missing_list_with_has() -> None:
    snap = household()
    snap.lists["Things to Buy"].append("AA Batteries")
    assert state_problems({"no_duplicates": True}, snap) == [
        "state: 'aa batteries' twice on Things to Buy"
    ]
    assert state_problems({"lists": [{"list": "packing", "has": ["sunscreen"]}]}, snap) == [
        "state: no list 'packing'"
    ]


def multi(id: str, rung: int, **fields) -> Case:
    return Case(id=id, category="multi", message="m", rung=rung, **fields)


def test_reply_each_needs_every_ask_told_of_and_state_allows_any_tools() -> None:
    c = multi("x", 1, reply_each=("milk", "vet"))
    told = score(c, [], ["Milk's on the list."], 2)
    assert not told.passed and "no reply tells of 'vet'" in told.problems
    both = score(c, [], ["Milk's on.", "And the vet task."], 2)
    assert both.passed, both.problems
    stated = multi("y", 1, state={"groceries": {"has": ["milk"]}})
    assert score(stated, [("add_to_list", {}), ("create_task", {})], ["Done."], 2).passed


def test_the_summary_gives_the_pass_rate_by_rung() -> None:
    outcomes = [
        score(multi("a", 1), [], ["ok"], 2),
        score(multi("b", 1, reply_must="nope"), [], ["ok"], 2),
        score(multi("c", 3), [], ["ok"], 2),
        score(Case(id="d", category="pantry", message="m"), [], ["ok"], 2),
    ]
    summary = summarise(outcomes)
    assert summary["rungs"] == {1: {"cases": 2, "passed": 1}, 3: {"cases": 1, "passed": 1}}
    assert "multi by rung: 1: 1/2, 3: 1/1" in format_summary("gemini", summary)


def test_the_multi_cases_climb_every_rung() -> None:
    cases = [c for c in load_cases() if c.category == "multi"]
    assert 18 <= len(cases) <= 24
    assert {c.rung for c in cases} == {1, 2, 3, 4, 5, 6}
    assert all(c.state for c in cases)
    assert all(len(c.turns) >= 2 for c in cases if c.rung == 5)
    assert all(c.message == c.said[-1] for c in cases)


def test_a_reminder_can_stand_for_a_task_when_the_case_allows() -> None:
    """The baseline's vet case: "remind me tomorrow morning to bring the cat carrier" became a
    9 am reminder, a fair reading (as reminder-green-tea)."""
    snap = household()
    snap.reminders.append(("Reminder: Bring the cat carrier", TODAY + timedelta(days=1)))
    want = {"title": "carrier", "due": "tomorrow"}
    assert state_problems({"tasks": [want]}, snap) == ["state: no open task with 'carrier'"]
    assert state_problems({"tasks": [{**want, "or_reminder": True}]}, snap) == []
    late = {"tasks": [{"title": "carrier", "due": "2026-10-23", "or_reminder": True}]}
    assert state_problems(late, snap) == ["state: no open task with 'carrier'"]
