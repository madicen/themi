"""F103d (Michael's bug #358, 17 Dec: "That should have been one message, not three"): an
errand "before my appointment". The scenario's day is Wednesday 21 October 2026, from 9 am,
Los Angeles; Erin's calendar is linked, home is 12 Main St."""

from __future__ import annotations

from typing import Any

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.travel import FakeTravel
from tests.scenarios.harness import Scenario
from tests.scenarios.test_calendar_events import on_primary
from tests.scenarios.test_travel import HOME, at, local, ready, tool_result
from tests.scenarios.test_triage import ERIN
from themi.core.wording import title_matches
from themi_google.before_which import vaguely_said

__all__ = ["ready"]  # the fixture

LIBRARY, CLUB = "5 Oak St", "9 Elm St"
SAID = "I have to return the books at the library before my appointment"


@pytest.fixture
async def day(scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel) -> FakeGcal:
    """Home to the library 10 min, the library to the club 20. Game day at 2 pm today, and a
    vet visit with no address tomorrow."""
    fake_travel.place(LIBRARY, 37.72, -122.43)
    fake_travel.place(CLUB, 37.75, -122.45)
    fake_travel.leg(HOME, LIBRARY, 10)
    fake_travel.leg(LIBRARY, CLUB, 20)
    ready.add_event(ERIN, local(14), local(17), summary="Game day", location=CLUB,
                    hangoutLink="https://meet.google.com/x")  # fmt: skip
    ready.add_event(ERIN, "2026-10-22T14:00:00-07:00", "2026-10-22T15:00:00-07:00",
                    summary="Vet visit")  # fmt: skip
    await scenario.run_periodic("calendar.busy")
    return ready


def errand(scenario: Scenario, before: str, **more: Any) -> None:
    scenario.primary.queue_tool_call(
        "add_calendar_event",
        {"title": "Return the books", "date": "2026-10-21", "start": "", "end": "",
         "location": LIBRARY, "calendar": "mine", "before": before, **more},
    )  # fmt: skip


async def test_the_one_event_left_today_is_the_one(scenario: Scenario, day: FakeGcal) -> None:
    """The model took it for tomorrow's, which has no address, and asked what time."""
    errand(scenario, "Vet visit", date="2026-10-22")
    scenario.primary.queue_text("")
    (card,) = await scenario.say("Erin", SAID)
    assert "for Game day at 2 pm" in card and card.endswith("Go ahead, or not now?")
    await scenario.tap("Erin", "Go ahead")
    assert on_primary(day)["Return the books"]["start"]["dateTime"].startswith("2026-10-21T13:")


async def test_two_today_is_one_card_and_a_tap_adds_it(scenario: Scenario, day: FakeGcal) -> None:
    day.add_event(ERIN, local(18), local(19), summary="Choir", location=CLUB)
    await scenario.run_periodic("calendar.busy")
    errand(scenario, "Game day")
    assert await scenario.say("Erin", SAID) == ["Return the books: before which one?"]
    assert scenario.last_buttons("Erin") == ["Game day, 2 pm", "Choir, 6 pm", "Not now"]
    assert "Return the books" not in on_primary(day)
    await scenario.tap("Erin", "Choir, 6 pm")
    assert "for Choir at 6 pm" in scenario.edits("Erin")[-1]["text"]
    assert on_primary(day)["Return the books"]["start"]["dateTime"].startswith("2026-10-21T17:")


async def test_the_card_is_answered_in_words_too(scenario: Scenario, day: FakeGcal) -> None:
    day.add_event(ERIN, local(18), local(19), summary="Choir", location=CLUB)
    await scenario.run_periodic("calendar.busy")
    errand(scenario, "Game day")
    await scenario.say("Erin", SAID)
    await scenario.say("Erin", "the choir one")
    assert "for Choir at 6 pm" in scenario.edits("Erin")[-1]["text"]


async def test_an_event_they_name_is_never_asked_about(scenario: Scenario, day: FakeGcal) -> None:
    day.add_event(ERIN, local(18), local(19), summary="Choir", location=CLUB)
    await scenario.run_periodic("calendar.busy")
    errand(scenario, "Game day (video call)")  # as the context's line had it
    scenario.primary.queue_text("")
    (reply,) = await scenario.say("Erin", "I have to return the books before game day")
    assert "for Game day at 2 pm" in reply


async def test_no_address_asks_for_the_address(scenario: Scenario, day: FakeGcal) -> None:
    errand(scenario, "Vet visit", date="2026-10-22")
    scenario.primary.queue_text("")
    replies = await scenario.say("Erin", "Tomorrow I have to return the books before the vet")
    assert replies == ["Where's Vet visit? With its address I can time the stop."]
    assert "not what time" in tool_result(scenario)


async def test_too_late_says_so_and_never_a_time_thats_gone(
    scenario: Scenario, day: FakeGcal
) -> None:
    await at(scenario, 13, 30)
    errand(scenario, "Game day")
    scenario.primary.queue_text("")
    (reply,) = await scenario.say("Erin", SAID)
    assert "Leave home now: at 5 Oak St about 1:40 pm (15 min there)" in reply
    assert "then Game day, about 15 min late." in reply
    await scenario.tap("Erin", "Go ahead")
    assert on_primary(day)["Return the books"]["start"]["dateTime"].startswith("2026-10-21T13:40")


@pytest.mark.parametrize(
    ("said", "vague"),
    [
        ("drop her off before my appointment", True),
        ("then I'll leave from there to go to my appointment", True),
        ("return the books before I go", True),
        ("before my dentist appointment", False),
        ("before we pick up the kids", False),
        ("return the books at 2", False),
    ],
)
def test_when_they_didnt_say_which(said: str, vague: bool) -> None:
    assert vaguely_said([said]) is vague


@pytest.mark.parametrize(
    "words",
    ["Game day (video call)", "2-7 pm: Game day", "Wed 21 Oct, 2-7 pm: Game day (at 9 Elm)"],
)
def test_the_contexts_own_line_names_the_event(words: str) -> None:
    assert title_matches(words, "Game day!")
    assert not title_matches(words, "Choir")
