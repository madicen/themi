"""F80e (Michael's bug #324, 5 Dec: "This exchange was like pulling teeth. Why couldn't it have
just done the right thing from the beginning"): an errand before an event is its own event,
timed from the drives, never a gas stop and never all day. The scenario's day is Wednesday
21 October 2026, from 9 am, Los Angeles; Erin's calendar is linked, home is 12 Main St."""

from __future__ import annotations

from datetime import datetime

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.travel import FakeTravel
from tests.scenarios.harness import Scenario
from tests.scenarios.test_calendar_events import on_primary
from tests.scenarios.test_travel import HOME, IN_LAWS, local, ready, remember, tool_result
from tests.scenarios.test_triage import ERIN
from themi.ai.types import ToolResult
from themi_google.events import said_stay, tied_event
from themi_google.route_stops import KINDS, StopPrefs, kind_of_named

__all__ = ["ready"]  # the fixture

PHARMACY = "555 Showers Dr"
ALLIE = "Pick up Allie"
FIRST = (
    "We should pick up Allie from the in-laws at 2 today. Before that, we should pick up "
    "ativan from our pharmacy"
)


@pytest.fixture
async def allie(scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel) -> FakeGcal:
    """Pick up Allie at the in-laws at 2 pm on Erin's calendar; home → the pharmacy 8 min,
    the pharmacy → the in-laws 10."""
    fake_travel.place(IN_LAWS, 37.75, -122.45)
    fake_travel.place(PHARMACY, 37.72, -122.43)
    remember(scenario, f"Husband's parents live at {IN_LAWS}.")
    fake_travel.leg(HOME, PHARMACY, 8)
    fake_travel.leg(PHARMACY, IN_LAWS, 10)
    ready.add_event(ERIN, local(14), local(15), summary=ALLIE, location=IN_LAWS)
    await scenario.run_periodic("calendar.busy")
    return ready


def ativan(**more: str) -> dict[str, str]:
    return {"title": "Pick up ativan", "date": "2026-10-21", "start": "", "end": "",
            "location": PHARMACY, "calendar": "mine", "details": "", "unread": "",
            "before": "", **more}  # fmt: skip


def minutes(event: dict) -> float:
    start = datetime.fromisoformat(event["start"]["dateTime"])
    end = datetime.fromisoformat(event["end"]["dateTime"])
    return (end - start).total_seconds() / 60


async def test_an_errand_given_as_a_stop_on_the_way_isnt_gas(
    scenario: Scenario, allie: FakeGcal
) -> None:
    """Reply 704: stop "CVS" was planned and said as "Gas at the CVS"."""
    scenario.primary.queue_tool_call(
        "add_calendar_event",
        {"title": "Visit Grandma", "date": "2026-10-21", "start": "16:00", "end": "",
         "location": IN_LAWS, "calendar": "mine", "details": "", "unread": "", "stop": "CVS"},
    )  # fmt: skip
    scenario.primary.queue_text("Which time for the pharmacy?")
    replies = await scenario.say("Erin", "Visit Grandma at 4 at the in-laws, stop at CVS first")
    result = tool_result(scenario)
    assert "isn't a kind of stop on the way" in result
    assert 'before = "Visit Grandma"' in result
    assert not any("Gas" in r for r in replies)
    assert "Visit Grandma" not in on_primary(allie)


async def test_an_untimed_errand_tied_to_another_event_isnt_all_day(
    scenario: Scenario, allie: FakeGcal
) -> None:
    """Reply 705: "Pick up ativan" went on as an all-day event; the message before said
    "Before that"."""
    scenario.primary.queue_text("Got it.")
    await scenario.say("Erin", FIRST)
    scenario.primary.queue_tool_call("add_calendar_event", ativan())
    scenario.primary.queue_text("When?")
    await scenario.say("Erin", "We're not getting gas, we're picking up medication")
    result = tool_result(scenario)
    assert f'They said it comes before {ALLIE}: send before = "{ALLIE}"' in result
    assert "Pick up ativan" not in on_primary(allie)


async def test_with_before_its_timed_from_the_drives_as_long_as_they_said(
    scenario: Scenario, allie: FakeGcal
) -> None:
    scenario.primary.queue_tool_call("add_calendar_event", ativan(before=ALLIE))
    scenario.primary.queue_text("Done.")
    replies = await scenario.say(
        "Erin",
        "Put picking up ativan on my calendar before we pick up Allie, it should take about "
        "20 minutes",
    )
    event = on_primary(allie)["Pick up ativan"]
    assert minutes(event) == 20
    assert "(20 min there)" in replies[0]
    assert event["start"]["dateTime"] == local(13, 30)  # 20 min there, 10 to the in-laws
    assert event["end"]["dateTime"] == local(13, 50)


async def test_an_all_day_errand_is_moved_to_just_before(
    scenario: Scenario, allie: FakeGcal
) -> None:
    """Reply 706: "Not all day, right before we pick up Allie" was moved to a made-up 12:30.
    Now change_calendar_event takes before, and times it from the drives."""
    allie.add_event(ERIN, "2026-10-21", "2026-10-22", summary="Pick up ativan",
                    location=PHARMACY)  # fmt: skip
    await scenario.run_periodic("calendar.busy")
    scenario.primary.queue_tool_call(
        "change_calendar_event",
        {"event": "Pick up ativan", "on": "2026-10-21", "calendar": "", "date": "",
         "start": "", "end": "", "location": "", "title": "", "notes": "", "notes_mode": "",
         "before": ALLIE},
    )  # fmt: skip
    scenario.primary.queue_text("Moved.")
    replies = await scenario.say(
        "Erin", "Not all day, we're picking up ativan right before we pick up Allie"
    )
    said = " ".join(replies)
    assert "Pick up ativan" in said and "1:35" in said and "1:50" in said  # 15 min, then 10
    assert "all day" not in said


def test_a_named_stop_is_gas_only_for_a_fuel_brand() -> None:
    gas = KINDS[0]
    assert kind_of_named("gas") is gas
    assert kind_of_named("the Shell on Oak") is gas
    assert kind_of_named("Chevron") is gas
    assert kind_of_named("CVS") is None
    assert kind_of_named("the pharmacy") is None
    assert kind_of_named("pick up ativan") is None
    assert kind_of_named("Costco", StopPrefs(("Costco",), (), 10)) is gas


def test_tied_and_stay_words() -> None:
    timed = [ALLIE, "Dentist"]
    assert tied_event([FIRST], "Pick up ativan", timed) == ALLIE
    assert tied_event(["Pick up ativan Saturday"], "Pick up ativan", timed) is None
    assert tied_event(["Get the cake on the way"], "Get the cake", ["Party"]) == "Party"
    assert tied_event(["Get the cake on the way"], "Get the cake", ["Party", "Gym"]) is None
    assert said_stay("Picking up ativan should take about 15 minutes") is not None
    assert said_stay("Picking up ativan should take about 15 minutes").seconds == 900  # type: ignore[union-attr]
    assert said_stay("pick up ativan at 15:00") is None


async def test_both_in_one_message_two_timed_events(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    """The scenario: the 5 Dec first line, done right in one reply: Allie at 2 (F80f), and
    the ativan errand before it, timed from the drives."""
    fake_travel.place(IN_LAWS, 37.75, -122.45)
    fake_travel.place(PHARMACY, 37.72, -122.43)
    fake_travel.leg(HOME, PHARMACY, 8)
    fake_travel.leg(PHARMACY, IN_LAWS, 10)
    scenario.primary.queue_tool_calls(
        [
            ("add_calendar_event",
             {"title": ALLIE, "date": "2026-10-21", "start": "14:00", "end": "",
              "location": IN_LAWS, "calendar": "mine", "details": "", "unread": ""}, None),
            ("add_calendar_event", ativan(before=ALLIE), None),
        ]
    )  # fmt: skip
    scenario.primary.queue_text("Both on.")
    await scenario.say("Erin", "Put on my calendar: " + FIRST)
    events = on_primary(ready)
    assert events[ALLIE]["start"]["dateTime"] == local(14)
    assert events["Pick up ativan"]["start"]["dateTime"] == local(13, 35)
    assert events["Pick up ativan"]["end"]["dateTime"] == local(13, 50)


# ----- F80f (bug #324, reply 704): "at 2" is when it starts, not when it ends -------------


def allie_at(start: str, end: str) -> dict[str, str]:
    return {"title": ALLIE, "date": "2026-10-21", "start": start, "end": end,
            "location": IN_LAWS, "calendar": "mine", "details": "", "unread": ""}  # fmt: skip


async def test_at_two_made_the_end_is_refused(scenario: Scenario, ready: FakeGcal) -> None:
    scenario.primary.queue_tool_call("add_calendar_event", allie_at("13:00", "14:00"))
    scenario.primary.queue_text("When?")
    await scenario.say("Erin", "Put picking up Allie on my calendar at 2 today")
    assert "They said at 2 pm: that's when it starts. Send start 14:00" in tool_result(scenario)
    assert ALLIE not in on_primary(ready)


async def test_at_two_as_the_start_goes_on(scenario: Scenario, ready: FakeGcal) -> None:
    scenario.primary.queue_tool_call("add_calendar_event", allie_at("14:00", ""))
    scenario.primary.queue_text("Done.")
    replies = await scenario.say("Erin", "Put picking up Allie on my calendar at 2 today")
    assert replies[0].startswith("On your calendar: Pick up Allie, Wed 21 Oct, 2-3 pm")


def test_which_said_times_are_a_start() -> None:
    from datetime import time

    from themi.core.tools import ToolFailed
    from themi_google.events import said_start, start_is_said

    assert said_start("pick up Allie at 2 today") == (time(2), time(14))
    assert said_start("at 2:30 pm") == (time(14, 30),)
    assert said_start("from 1 to 2") == ()
    assert said_start("the party is 1-2, be there at 1") == ()  # a range said
    assert said_start("be there by 2") == ()
    assert said_start("at 2, then at 4") == ()  # two times: not this check's to read
    with pytest.raises(ToolFailed, match="at 2:30 pm"):
        start_is_said("the call at 2:30", "13:30", "14:30")
    start_is_said("pick up Allie at 2", "14:00", "")  # the start: fine
    start_is_said("pick up Allie at 2", "14:00", "15:00")
    start_is_said("from 1 to 2", "13:00", "14:00")  # a range: fine
    start_is_said("by 2", "13:00", "14:00")


# ----- F81a (F80h's baseline): an errand before an event, with times sent -------------------


def test_a_bare_hour_before_an_event_is_the_one_before_it() -> None:
    from zoneinfo import ZoneInfo

    from themi_google.events import before_hour

    two = datetime(2026, 10, 21, 14, tzinfo=ZoneInfo("America/Los_Angeles"))
    assert before_hour("1:35", two) == "13:35"
    assert before_hour("1", two) == "13:00"
    assert before_hour("11:30", two) == "11:30"
    assert before_hour("12:15", two) == "12:15"
    assert before_hour("2", two) == "14:00"  # ends as it starts: the drive check says
    assert before_hour("13:35", two) == "13:35"  # 24-hour: as given
    assert before_hour("1:35 pm", two) == "1:35 pm"
    assert before_hour("3", two) == "03:00"  # 3 pm is after it: the morning


async def test_an_errand_timed_beside_its_event_is_refused(
    scenario: Scenario, allie: FakeGcal
) -> None:
    """The baseline's first turn: ativan 2-3 pm, no before, after "Before that"."""
    scenario.primary.queue_tool_call("add_calendar_event", ativan(start="14:00", end="15:00"))
    scenario.primary.queue_text("When?")
    await scenario.say("Erin", "Put on my calendar: " + FIRST)
    result = tool_result(scenario)
    assert f"They said it comes before {ALLIE} (2:00 pm)" in result
    assert f'Send before = "{ALLIE}"' in result
    assert "Pick up ativan" not in on_primary(allie)


async def test_an_errand_timed_well_before_goes_on(scenario: Scenario, allie: FakeGcal) -> None:
    """A time they said, well before the event, is theirs (EV, Michael 2026-12-17: one the
    model made up isn't; see the next test)."""
    scenario.primary.queue_tool_call("add_calendar_event", ativan(start="13:00", end="13:30"))
    scenario.primary.queue_text("Done.")
    await scenario.say("Erin", "Put on my calendar: " + FIRST + " at 1")
    assert on_primary(allie)["Pick up ativan"]["start"]["dateTime"] == local(13)


async def test_a_made_up_time_for_a_tied_errand_is_refused(
    scenario: Scenario, allie: FakeGcal
) -> None:
    """EV (multi-allie-exchange): "Before that, we should pick up ativan" with no time, and
    the model sent 1:15 pm; it went on at a time nobody said. Michael, 2026-12-17: refuse it,
    so Themi times it from the drives."""
    scenario.primary.queue_tool_call("add_calendar_event", ativan(start="13:15", end="13:30"))
    scenario.primary.queue_text("When?")
    await scenario.say("Erin", "Put on my calendar: " + FIRST)
    assert f'They said it comes before {ALLIE}: send before = "{ALLIE}"' in tool_result(scenario)
    assert "Pick up ativan" not in on_primary(allie)
    scenario.primary.queue_tool_call("add_calendar_event", ativan(start="13:15", end="13:30"))
    scenario.primary.queue_text("Done.")
    await scenario.say(
        "Erin", "Put on my calendar: pick up ativan at the pharmacy at 1:15 before that"
    )
    assert on_primary(allie)["Pick up ativan"]["start"]["dateTime"] == local(13, 15)


async def put_ativan_on(scenario: Scenario) -> None:
    scenario.primary.queue_tool_call("add_calendar_event", ativan(before=ALLIE))
    scenario.primary.queue_text("Done.")
    await scenario.say("Erin", "Put picking up ativan on my calendar before we pick up Allie")


def change_ativan(start: str, end: str) -> dict[str, str]:
    return {"event": "Pick up ativan", "on": "2026-10-21", "calendar": "", "date": "",
            "start": start, "end": end, "location": "", "title": "", "notes": "",
            "notes_mode": "", "before": ALLIE}  # fmt: skip


async def test_a_bare_time_with_before_is_pm_not_am(scenario: Scenario, allie: FakeGcal) -> None:
    """The baseline's last turn: start "1:35", end "1:50" with before went on at 1:35 am.
    F110a: the time is in their words (one nobody said is timed from the drives instead)."""
    await put_ativan_on(scenario)
    scenario.primary.queue_tool_call("change_calendar_event", change_ativan("1:30", "1:45"))
    scenario.primary.queue_text("Moved.")
    replies = await scenario.say("Erin", "Move picking up ativan to 1:30, before Allie")
    event = on_primary(allie)["Pick up ativan"]
    assert event["start"]["dateTime"] == local(13, 30)
    assert event["end"]["dateTime"] == local(13, 45)
    said = " ".join(replies)
    assert "am" not in said.replace("Leave", "")
    assert "Leave there by 1:50 pm for Pick up Allie at 2:00 pm." in said


async def test_times_with_before_that_dont_leave_the_drive_are_refused(
    scenario: Scenario, allie: FakeGcal
) -> None:
    await put_ativan_on(scenario)
    scenario.primary.queue_tool_call("change_calendar_event", change_ativan("13:45", "14:00"))
    scenario.primary.queue_text("Hmm.")
    await scenario.say("Erin", "Move picking up ativan to 1:45, right before Allie")  # F110a
    result = tool_result(scenario)
    assert "doesn't end before Pick up Allie (2:00 pm, 10 min drive)" in result
    assert "(1:35 pm-1:50 pm)" in result and "end by 1:50 pm" in result
    assert on_primary(allie)["Pick up ativan"]["start"]["dateTime"] == local(13, 35)


SNACKS = (
    "Add picking up snacks at the pharmacy at 555 Showers Dr on the way to pick up Allie to "
    "my calendar"
)


def allie_notes(notes: str) -> dict[str, str]:
    return {"event": "Pick up Allie", "on": "", "calendar": "", "date": "", "start": "",
            "end": "", "location": "", "title": "", "notes": notes, "notes_mode": "add",
            "location_from": "", "location_from_on": "", "before": ""}  # fmt: skip


async def test_f81f_an_errand_asked_for_on_the_calendar_isnt_a_note(
    scenario: Scenario, allie: FakeGcal
) -> None:
    """F80h's second run: the snacks went into soccer practice's notes as a card."""
    scenario.primary.queue_tool_call(
        "change_calendar_event", allie_notes("picking up snacks at 555 Showers Dr")
    )
    scenario.primary.queue_tool_call(
        "add_calendar_event", ativan(title="Pick up snacks", before=ALLIE)
    )
    scenario.primary.queue_text("Done.")
    await scenario.say("Erin", SNACKS)
    results = [
        block.content
        for message in scenario.primary.last_request.messages
        for block in message.content
        if isinstance(block, ToolResult)
    ]
    assert any(
        "that's its own event. Use add_calendar_event" in r and 'before = "Pick up Allie"' in r
        for r in results
    )
    assert scenario.app.db.one("SELECT 1 FROM pending_actions WHERE status = 'pending'") is None
    events = on_primary(allie)
    assert "description" not in events[ALLIE] or "snacks" not in events[ALLIE]["description"]
    snacks = events["Pick up snacks"]
    assert snacks["end"]["dateTime"] <= events[ALLIE]["start"]["dateTime"]


async def test_f81f_a_note_they_asked_for_still_goes_on(
    scenario: Scenario, allie: FakeGcal
) -> None:
    scenario.primary.queue_tool_call("change_calendar_event", allie_notes("bring snacks"))
    scenario.primary.queue_text("Go ahead?")
    await scenario.say("Erin", "Add a note to pick up Allie on my calendar: bring snacks")
    assert "notes" in tool_result(scenario)
    assert "its own event" not in tool_result(scenario)


ASK_ATIVAN = "Put on my calendar: pick up ativan at 555 Showers Dr before picking up Allie at 2"


async def ativan_made(scenario: Scenario) -> None:
    scenario.primary.queue_tool_call("add_calendar_event", ativan(before=ALLIE))
    scenario.primary.queue_text("Done.")
    await scenario.say("Erin", ASK_ATIVAN)


def ativan_by(**more: str) -> dict[str, str]:
    return {"event": "Pick up ativan", "on": "", "calendar": "", "date": "", "start": "",
            "end": "", "location": "", "title": "", "notes": "", "notes_mode": "",
            "location_from": "", "location_from_on": "", "before": "", **more}  # fmt: skip


def results(scenario: Scenario) -> list[str]:
    return [
        block.content
        for message in scenario.primary.last_request.messages
        for block in message.content
        if isinstance(block, ToolResult)
    ]


async def test_f81g_a_correction_moves_the_event_it_corrects(
    scenario: Scenario, allie: FakeGcal
) -> None:
    await ativan_made(scenario)
    assert "Pick up ativan" in on_primary(allie)
    scenario.primary.queue_tool_call(
        "delete_calendar_event", {"event": "Pick up ativan", "on": "", "calendar": ""}
    )
    scenario.primary.queue_tool_call(
        "change_calendar_event", ativan_by(date="2026-10-21", start="13:30", end="13:45")
    )
    scenario.primary.queue_text("Moved.")
    await scenario.say("Erin", "Not all day, it's right before Allie")
    assert any(
        'To change "Pick up ativan", use change_calendar_event' in r for r in results(scenario)
    )
    event = on_primary(allie)["Pick up ativan"]
    assert event["start"]["dateTime"].startswith("2026-10-21T13:30")


async def test_f81g_a_remake_of_an_event_they_asked_for_needs_no_card(
    scenario: Scenario, allie: FakeGcal
) -> None:
    await ativan_made(scenario)
    scenario.primary.queue_tool_call(
        "delete_calendar_event", {"event": "Pick up ativan", "on": "", "calendar": ""}
    )
    scenario.primary.queue_tool_call("add_calendar_event", ativan(before=ALLIE))
    scenario.primary.queue_text("Redone.")
    await scenario.say("Erin", "Redo pick up ativan please")
    assert scenario.app.db.one("SELECT 1 FROM pending_actions WHERE status = 'pending'") is None
    assert "Pick up ativan" in on_primary(allie)


async def test_f81g_remove_still_deletes(scenario: Scenario, allie: FakeGcal) -> None:
    await ativan_made(scenario)
    scenario.primary.queue_tool_call(
        "delete_calendar_event", {"event": "Pick up ativan", "on": "", "calendar": ""}
    )
    scenario.primary.queue_text("Removed.")
    await scenario.say("Erin", "Remove pick up ativan")
    assert "Pick up ativan" not in on_primary(allie)


def test_f81g_a_card_is_never_said_as_done() -> None:
    from themi.core.agent import _cards_not_done

    card = "Pick up ativan, Wed 21 Oct, 1:35-1:50 pm (at 555 Showers Dr), for your calendar"
    reply = '"Pick up ativan" is set for right before "Pick up Allie" on your calendar.'
    assert _cards_not_done(reply, [card]) == f"{card}: that's waiting for a yes on the card above."
    assert _cards_not_done("Allie is at 2.", [card]) == "Allie is at 2."
    assert _cards_not_done(reply, []) == reply


async def test_with_no_picture_unread_is_never_a_question_about_one(
    scenario: Scenario, allie: FakeGcal
) -> None:
    """EV: the model left a stray "}" in unread; Themi asked what "the picture" didn't show,
    with no picture sent."""
    scenario.primary.queue_tool_call(
        "add_calendar_event", ativan(start="13:30", end="13:45", unread="}")
    )
    scenario.primary.queue_text("Added.")
    await scenario.say("Erin", "Pick up ativan at the pharmacy at 1:30 today, for 15 minutes")
    said = tool_result(scenario)
    assert "picture" not in said, said
    assert "Staged for approval" in said and "Pick up ativan, Wed 21 Oct, 1:30-1:45 pm" in said
