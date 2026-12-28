"""F114f: Erin's PHP week, asked for on Sunday 27 December 2026 at 21:10, went on the calendar
in January 2028. Now the year is refused, and the five days are one card that says which week."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.google_oauth import FakeGoogle
from tests.scenarios.harness import Scenario
from tests.scenarios.test_calendar_events import tool_result
from tests.scenarios.test_triage import ERIN, link
from themi import clock

PACIFIC = ZoneInfo("America/Los_Angeles")
SAID = "Each weekday next week I have PHP at AMAE from 9:30 to 3:30"


@pytest.fixture
async def sunday(
    scenario: Scenario, fake_google: FakeGoogle, fake_gcal: FakeGcal, site: httpx.AsyncClient
) -> FakeGcal:
    clock.advance(datetime(2026, 12, 27, 21, 10, tzinfo=PACIFIC) - clock.now())
    await link(scenario, site, fake_google, "Erin", ERIN)
    return fake_gcal


def php(date: str, *also: str, **more: Any) -> dict[str, Any]:
    return {
        "title": "PHP", "date": date, "start": "09:30", "end": "15:30", "location": "",
        "calendar": "mine", "also_on": list(also), **more,
    }  # fmt: skip


async def say(scenario: Scenario, said: str, args: dict[str, Any]) -> list[str]:
    scenario.primary.queue_tool_call("add_calendar_event", args)
    scenario.primary.queue_text("Okay.")
    return await scenario.say("Erin", said)


def days(fake: FakeGcal) -> list[str]:
    return sorted(e["start"]["dateTime"][:10] for e in fake.events(ERIN, ERIN))


async def test_reply_850_the_wrong_year_is_refused(scenario: Scenario, sunday: FakeGcal) -> None:
    await say(scenario, SAID, php("2028-01-03"))
    result = tool_result(scenario)
    assert "they didn't say 2028" in result and "Sunday 27 December 2026" in result
    assert days(sunday) == [] and "Go ahead" not in scenario.last_buttons("Erin")


async def test_the_five_days_are_one_card(scenario: Scenario, sunday: FakeGcal) -> None:
    week = ["2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-01"]
    await say(scenario, SAID, php(*week))
    card = scenario.inbox("Erin")[-1]
    assert "PHP, Mon 28 Dec, 9:30 am-3:30 pm, and the same on Tue 29 Dec, Wed 30 Dec, " in card
    assert "Thu 31 Dec and Fri 01 Jan, for your calendar" in card
    assert "If you meant the week of Mon 04 Jan, say so and I'll change it." in card
    assert days(sunday) == []
    await scenario.tap("Erin", "Go ahead")
    assert days(sunday) == week
    assert "and the same on Tue 29 Dec" in scenario.edits("Erin")[-1]["text"]


async def test_the_other_week_takes_the_cards_place(scenario: Scenario, sunday: FakeGcal) -> None:
    """Asked for outright, it's still a card: which week isn't clear."""
    await say(scenario, "Put PHP on my calendar next week", php("2026-12-28"))
    assert days(sunday) == []
    await say(scenario, "I meant the week of the 4th", php("2027-01-04", "2027-01-05"))
    rows = scenario.app.db.query(
        "SELECT status FROM pending_actions WHERE executor = 'calendar.add_event' ORDER BY id"
    )
    assert rows[0]["status"] not in ("pending", "snoozed", "done")
    assert len(rows) == 2


async def test_a_change_is_checked_too(scenario: Scenario, sunday: FakeGcal) -> None:
    await say(scenario, "Put PHP on my calendar tomorrow at 9:30", php("2026-12-28"))
    assert days(sunday) == ["2026-12-28"]
    scenario.primary.queue_tool_call(
        "change_calendar_event",
        {"event": "PHP", "on": "", "calendar": "", "date": "2028-01-04", "start": "", "end": "",
         "location": "", "title": "", "notes": "", "notes_mode": ""},
    )  # fmt: skip
    scenario.primary.queue_text("Okay.")
    await scenario.say("Erin", "Move PHP to Tuesday")
    assert "they didn't say 2028" in tool_result(scenario)
    assert days(sunday) == ["2026-12-28"]
