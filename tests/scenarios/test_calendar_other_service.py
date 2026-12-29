"""IN6a: Themi's events at a service that picks its own ids and writes to guests by itself.
Erin's Google account isn't used for calendars here, so "mine" is her work calendar. The clock
starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

import pytest

from tests.scenarios.harness import Scenario
from tests.scenarios.test_calendar_details import linked, local
from tests.scenarios.test_calendar_events import dentist, say, tool_result
from tests.scenarios.test_calendar_two_services import Work, work
from themi.calendars import Can
from themi.core import keys
from themi_google.event_guests import HAS_GUESTS_TEXT

__all__ = ["linked", "work"]  # fixtures, shared with the other calendar scenarios


@pytest.fixture
def mine(scenario: Scenario, work: Work) -> Work:
    work.can = Can(write=True)
    scenario.app.db.execute(
        "UPDATE account_uses SET switched_on = 0 WHERE use = 'calendar' AND account_id IN "
        "(SELECT id FROM linked_accounts WHERE provider = 'google')"
    )
    return work


def written(scenario: Scenario) -> list[tuple[str, str, str]]:
    return [
        (r["what_for"], r["state"], r["event_id"])
        for r in scenario.app.db.query("SELECT * FROM calendar_written ORDER BY id")
    ]


async def move(scenario: Scenario, words: str, hour: int, day: int = 27) -> list[str]:
    args = {
        "event": words, "on": "", "date": f"2026-10-{day}", "start": f"{hour}:00", "end": "",
    }  # fmt: skip
    return await say(scenario, f"Move the {words} to {hour - 12}", "move_calendar_event", args)


async def test_an_event_is_known_by_the_id_the_service_gave_it(
    scenario: Scenario, mine: Work
) -> None:
    ask = "Put the dentist on my calendar Tuesday at 3"
    await say(scenario, ask, "add_calendar_event", dentist())
    (event_id,) = mine.events
    account = scenario.app.db.scalar("SELECT id FROM linked_accounts WHERE provider = 'work'")
    kept = f"{account}:{event_id}"
    assert written(scenario) == [("event:1", "on", kept)]
    assert scenario.app.db.scalar("SELECT event_id FROM themi_events") == kept
    await move(scenario, "dentist", 16)
    assert mine.events[event_id].starts == datetime.fromisoformat(local(16, day=27))
    await say(
        scenario, "Cancel the dentist", "delete_calendar_event",
        {"event": "dentist", "on": "", "calendar": ""},
    )  # fmt: skip
    assert not mine.events and written(scenario) == [("event:1", "gone", kept)]


async def test_a_lost_answer_makes_one_event_and_two_can_wait_at_once(
    scenario: Scenario, mine: Work
) -> None:
    events, erin = scenario.app.services.get(keys.events), scenario.member("Erin")

    def payload(title: str, hour: int) -> dict[str, object]:
        return {
            "title": title, "location": "", "starts": local(hour, day=27),
            "ends": local(hour + 1, day=27), "all_day": False, "calendar": "mine",
            "source": "chat",
        }  # fmt: skip

    mine.lose_answers = 2
    for title, hour in (("Dentist", 15), ("Piano", 17)):
        with pytest.raises(Exception, match="lost"):
            await events.make(erin, payload(title, hour), f"key-{title}")
    assert [state for _, state, _ in written(scenario)] == ["waiting", "waiting"]
    for title, hour in (("Dentist", 15), ("Piano", 17)):
        await events.make(erin, payload(title, hour), f"key-{title}")
    assert sorted(e.title for e in mine.events.values()) == ["Dentist", "Piano"]
    assert [state for _, state, _ in written(scenario)] == ["on", "on"]


async def test_someone_elses_change_meanwhile_is_kept(scenario: Scenario, mine: Work) -> None:
    await say(scenario, "Put the dentist on my calendar Tuesday at 3", "add_calendar_event",
              dentist())  # fmt: skip
    (event_id,) = mine.events
    mine.meanwhile = [lambda: mine.renames(event_id, "Dentist, with Ana")]
    await move(scenario, "dentist", 16)
    event = mine.events[event_id]
    assert (event.title, event.starts) == (
        "Dentist, with Ana", datetime.fromisoformat(local(16, day=27)),
    )  # fmt: skip
    mine.meanwhile = [lambda: mine.renames(event_id, "Once")] * 2
    await move(scenario, "dentist", 17)
    assert "Themi left it alone" in tool_result(scenario)
    assert mine.events[event_id].starts == datetime.fromisoformat(local(16, day=27))


async def test_guests_always_mean_a_card(scenario: Scenario, mine: Work) -> None:
    """Even for an event Themi made, which it otherwise changes at once."""
    await say(scenario, "Put the dentist on my calendar Tuesday at 3", "add_calendar_event",
              dentist())  # fmt: skip
    (event_id,) = mine.events
    mine.events[event_id] = replace(mine.events[event_id], guests=3)
    replies = await move(scenario, "dentist", 16)
    assert "3 guests will get an email about this." in replies[0]
    assert mine.events[event_id].starts == datetime.fromisoformat(local(15, day=27))
    await scenario.tap("Erin", "Go ahead")
    assert mine.events[event_id].starts == datetime.fromisoformat(local(16, day=27))


async def test_guests_added_after_the_card_stop_it(scenario: Scenario, mine: Work) -> None:
    sync = mine.has("Team sync", local(14, day=27), local(15, day=27))
    await scenario.run_periodic("calendar.busy")
    await move(scenario, "team sync", 16)
    mine.events[sync] = replace(mine.events[sync], guests=1)
    await scenario.tap("Erin", "Go ahead")
    assert mine.events[sync].starts == datetime.fromisoformat(local(14, day=27))
    said = scenario.app.db.scalar("SELECT result FROM pending_actions ORDER BY id DESC LIMIT 1")
    assert said == HAS_GUESTS_TEXT


async def test_someone_elses_invitation(scenario: Scenario, mine: Work) -> None:
    party = mine.has("Party", local(14, day=27), local(15, day=27), guests=2, organizes=False)
    await scenario.run_periodic("calendar.busy")
    await move(scenario, "party", 16)
    assert "only they can change it" in tool_result(scenario)
    replies = await say(
        scenario, "Cancel the party", "delete_calendar_event",
        {"event": "party", "on": "", "calendar": ""},
    )  # fmt: skip
    assert "they may hear that you declined" in replies[0] and party in mine.events
    await scenario.tap("Erin", "Go ahead")
    assert party not in mine.events


async def test_a_calendar_themi_can_only_read_takes_no_events(
    scenario: Scenario, mine: Work
) -> None:
    mine.can = Can()
    await say(scenario, "Put the dentist on my calendar Tuesday at 3", "add_calendar_event",
              dentist())  # fmt: skip
    assert "haven't linked" in tool_result(scenario) and not mine.events
