"""K4: travel time and "time to get ready". The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.travel import FakeTravel
from tests.fixtures.web import flash, sign_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_calendar_events import on_primary
from tests.scenarios.test_triage import ERIN, link
from themi import clock
from themi.core import keys
from themi.core.calendar_view import CalendarPreferences
from themi_google.travel import TravelPreferences

PACIFIC = ZoneInfo("America/Los_Angeles")
HOME = "12 Main St, Springfield"


def local(hour: int, minute: int = 0, day: int = 21) -> str:
    return datetime(2026, 10, day, hour, minute, tzinfo=PACIFIC).isoformat()


@pytest.fixture
async def ready(
    scenario: Scenario,
    fake_google: FakeGoogle,
    fake_gcal: FakeGcal,
    fake_travel: FakeTravel,
    site: httpx.AsyncClient,
) -> FakeGcal:
    """Erin's calendar linked, home saved, and a few places on the map."""
    await link(scenario, site, fake_google, "Erin", ERIN)
    fake_travel.place(HOME, 37.700, -122.400)
    fake_travel.place("Smile Dental", 37.780, -122.420)  # about 9 km away
    fake_travel.place("Next door", 37.7005, -122.4005)
    csrf = await sign_in(scenario, site, "Erin")
    await site.post("/family/home", data={"csrf": csrf, "address": HOME})
    fake_travel.minutes = 35
    return fake_gcal


async def at(scenario: Scenario, hour: int, minute: int = 0, day: int = 21) -> list[str]:
    """Move to that local time, read the calendar, run the job; the heads-ups so far."""
    target = datetime(2026, 10, day, hour, minute, tzinfo=PACIFIC)
    clock.advance(target - clock.now())
    await scenario.run_periodic("calendar.busy")
    await scenario.run_periodic("travel.heads_up")
    await scenario.app.outbox.flush()
    rows = scenario.app.db.query("SELECT text FROM outbox WHERE kind = 'travel' ORDER BY id")
    return [r["text"] for r in rows]


async def test_the_heads_up_comes_when_its_time_to_get_ready(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    assert await at(scenario, 13) == []
    assert fake_travel.count("route") == 0  # not close yet: no lookup
    assert await at(scenario, 14) == []  # leave 2:25, get ready from 2:10
    assert await at(scenario, 14, 10) == [
        '"Dentist" at 3 pm, about 35 min with traffic: leave around 2:25 pm.'
    ]
    assert any(t.startswith('"Dentist" at 3 pm') for t in scenario.inbox("Erin"))
    assert await at(scenario, 14, 15) == [
        '"Dentist" at 3 pm, about 35 min with traffic: leave around 2:25 pm.'
    ]  # once


async def test_the_heads_up_isnt_held_to_the_leave_time(
    scenario: Scenario, ready: FakeGcal
) -> None:
    """Bug #91 ("traffic was considered, but prep time wasn't"): queued at 3:33 to get ready,
    pacing held it to the leave time, 3:49, so there was no time to get ready."""
    erin = scenario.member("Erin")
    scenario.app.db.execute("UPDATE members SET daily_limit = 0 WHERE id = ?", (erin.id,))
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await at(scenario, 14, 10)
    assert any(t.startswith('"Dentist" at 3 pm') for t in scenario.inbox("Erin"))


async def test_nothing_for_calls_all_day_things_or_home(
    scenario: Scenario, ready: FakeGcal
) -> None:
    ready.add_event(ERIN, local(15), local(16), summary="1:1", location="Google Meet",
                    hangoutLink="https://meet.google.com/x")  # fmt: skip
    ready.add_event(
        ERIN, "2026-10-21", "2026-10-22", all_day=True, summary="Trip", location="Smile Dental"
    )
    ready.add_event(ERIN, local(15), local(16), summary="Coffee", location="Next door")
    ready.add_event(ERIN, local(15), local(16), summary="Focus time")
    assert await at(scenario, 14, 30) == []


async def test_a_place_with_a_video_link_is_still_a_drive(
    scenario: Scenario, ready: FakeGcal
) -> None:
    """F103c (Michael's bug #359): Google adds a Meet link to an event with guests, and the
    event's address was left out everywhere."""
    ready.add_event(ERIN, local(15), local(16), summary="Game day", location="Smile Dental",
                    hangoutLink="https://meet.google.com/x")  # fmt: skip
    await at(scenario, 14, 10)
    assert any(t.startswith('"Game day" at 3 pm') for t in scenario.inbox("Erin"))


async def test_without_a_key_its_a_rough_guess(
    scenario: Scenario,
    fake_google: FakeGoogle,
    fake_gcal: FakeGcal,
    fake_travel: FakeTravel,
    site: httpx.AsyncClient,
) -> None:
    fake_travel.use_tomtom = False  # too late for the app's client: make a new one
    travel = scenario.app.services.maybe(keys.travel)
    assert travel is not None
    travel.client = fake_travel.client()
    await link(scenario, site, fake_google, "Erin", ERIN)
    fake_travel.place(HOME, 37.700, -122.400)
    fake_travel.place("Smile Dental", 37.780, -122.420)
    await travel.set_home(HOME)
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    assert await at(scenario, 14, 20) == [  # F38b: at 2:30 it's late, and says so
        '"Dentist" at 3 pm, about 25 min (a rough guess, without traffic): leave around 2:35 pm.'
    ]
    assert fake_travel.count("nominatim") == 2 and fake_travel.count("route") == 0


async def test_a_moved_event_gets_a_new_one_and_settings_count(
    scenario: Scenario, ready: FakeGcal
) -> None:
    eid = ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await at(scenario, 14, 10)
    ready.calendar(ERIN, ERIN).events[eid].update(  # type: ignore[union-attr]
        start={"dateTime": local(17)}, end={"dateTime": local(18)}
    )
    erin = scenario.member("Erin")
    scenario.app.store.save_preferences(erin, erin.id, TravelPreferences, getting_ready_minutes=30)
    assert len(await at(scenario, 15, 45)) == 1  # leave 4:25, get ready from 3:55 (F38b: SLACK 5)
    assert (await at(scenario, 15, 55))[-1] == (
        '"Dentist" at 5 pm, about 35 min with traffic: leave around 4:25 pm.'
    )
    scenario.app.store.save_preferences(erin, erin.id, TravelPreferences, leave_heads_up=False)
    ready.add_event(ERIN, local(20), local(21), summary="Dinner", location="Smile Dental")
    assert len(await at(scenario, 19, 30)) == 2  # switched off: nothing new


async def test_a_failed_route_falls_back_to_an_estimate(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    fake_travel.fail("route", 500)
    assert await at(scenario, 14, 20) == [  # F38b: at 2:30 it's late, and says so
        '"Dentist" at 3 pm, about 25 min (a rough guess, without traffic): leave around 2:35 pm.'
    ]


async def test_the_family_page_saves_home(
    scenario: Scenario, fake_travel: FakeTravel, site: httpx.AsyncClient
) -> None:
    fake_travel.place(HOME, 37.700, -122.400)
    csrf = await sign_in(scenario, site, "Erin")
    await site.post("/family/home", data={"csrf": csrf, "address": "Nowhere Lane"})
    assert "found on the map. Try adding the city" in await flash(site, "/family")
    await site.post("/family/home", data={"csrf": csrf, "address": HOME})
    page = await flash(site, "/family")
    assert "Home saved" in page and f'value="{HOME}"' in page
    travel = scenario.app.services.maybe(keys.travel)
    assert travel is not None and travel.home() is not None


# ----- K4b: drive time on request -------------------------------------------------------


def tool_result(scenario: Scenario) -> str:
    from themi.ai.types import ToolResult

    return [
        block.content
        for message in scenario.primary.last_request.messages
        for block in message.content
        if isinstance(block, ToolResult)
    ][-1]


async def ask(scenario: Scenario, who: str, event: str, address: str) -> str:
    scenario.primary.queue_tool_call("drive_time", {"event": event, "address": address})
    scenario.primary.queue_text("About that long.")
    await scenario.say(who, "How long will it take to drive there?")
    return tool_result(scenario)


async def test_the_drive_to_the_next_matching_event(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.place("Kids Clinic, 4 Elm St", 37.760, -122.430)
    ready.add_event(ERIN, local(10, day=23), local(11, day=23), summary="Pediatrics: Rosie",
                    location="Kids Clinic, 4 Elm St")  # fmt: skip
    ready.add_event(ERIN, local(10, day=30), local(11, day=30), summary="Pediatrics: Rosie",
                    location="Kids Clinic, 4 Elm St")  # fmt: skip
    await scenario.run_periodic("calendar.busy")
    result = await ask(scenario, "Erin", "pediatrics", "")
    assert '<data source="calendars">\nPediatrics: Rosie, Fri 23 Oct, 10-11 am' in result
    assert (
        "About 35 min from home with traffic: leave around 9:25 am, and start getting ready "
        "around 9:10 am. The heads-up to get ready comes then, at about 9:10 am."
    ) in result  # bug #24: Themi had said there were no advance reminders
    (_, params) = [c for c in fake_travel.calls if c[0] == "route"][-1]
    arrive = datetime.fromisoformat(params["arriveAt"])
    assert arrive == datetime(2026, 10, 23, 10, tzinfo=PACIFIC)  # timed for the start


async def test_a_typed_address_is_right_now(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    result = await ask(scenario, "Erin", "", "Smile Dental")
    assert result == "To Smile Dental: about 35 min from home with traffic, leaving now."


async def test_what_it_cant_answer(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    ready.add_event(
        ERIN, local(15), local(16), summary="Standup", hangoutLink="https://meet.google.com/x"
    )
    ready.add_event(ERIN, local(17), local(18), summary="Pick up the cake")
    await scenario.run_periodic("calendar.busy")
    assert "No upcoming event of theirs matches" in await ask(scenario, "Erin", "pediatrics", "")
    assert "is a video call" in await ask(scenario, "Erin", "standup", "")
    assert "has no address" in await ask(scenario, "Erin", "cake", "")
    assert "wasn't found on the map" in await ask(scenario, "Erin", "", "Nowhere Lane")


async def test_only_events_they_may_see(
    scenario: Scenario,
    ready: FakeGcal,
    fake_google: FakeGoogle,
    site: httpx.AsyncClient,
) -> None:
    await link(scenario, site, fake_google, "Husband", "him@gmail.com")
    ready.add_event(
        "him@gmail.com", local(15), local(16), summary="Dentist", location="Smile Dental"
    )
    await scenario.run_periodic("calendar.busy")
    assert "No upcoming event of theirs matches" in await ask(scenario, "Erin", "dentist", "")
    husband = scenario.member("Husband")
    scenario.app.store.save_preferences(
        husband, husband.id, CalendarPreferences, calendar_details="partner"
    )
    result = await ask(scenario, "Erin", "dentist", "")
    assert "Husband: Dentist, Wed 21 Oct, 3-4 pm" in result
    assert "The heads-up to get ready goes to Husband, whose calendar it's on" in result
    scenario.app.store.save_preferences(
        husband, husband.id, TravelPreferences, leave_heads_up=False
    )
    assert "Husband has the heads-up switched off" in await ask(scenario, "Erin", "dentist", "")


async def test_words_match_loosely(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    """Bug #20: "her tutoring appointment" didn't find "Tutor Gabriel (Illems)"."""
    fake_travel.place("790 La Para Ave", 37.705, -122.405)
    ready.add_event(ERIN, local(16, day=29), local(17, day=29), summary="Tutor Gabriel (Illems)",
                    location="790 La Para Ave")  # fmt: skip
    await scenario.run_periodic("calendar.busy")
    assert "Tutor Gabriel (Illems), Thu 29 Oct, 4-5 pm" in await ask(
        scenario, "Erin", "tutoring appointment", ""
    )


PARENTS = "790 La Para Ave, Palo Alto, CA 94306"


def remember(scenario: Scenario, fact: str) -> None:
    now = clock.now().isoformat()
    scenario.app.db.execute(
        "INSERT INTO facts (scope, member_id, subject, fact, created_at, updated_at) "
        "VALUES ('family', NULL, 'places', ?, ?, ?)",
        (fact, now, now),
    )


async def test_bug_154_parents_house_is_the_remembered_address(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    """Bug #154: "parent's house" went to the map, which found a place near Oroville."""
    fake_travel.place(PARENTS, 37.75, -122.45)
    fake_travel.place("parent's house", 39.437, -121.593)  # the wrong one, 230 km away
    remember(scenario, f"Erin's parents' address is {PARENTS}.")
    result = await ask(scenario, "Erin", "", "parent's house")
    assert result == (
        f"To parent's house ({PARENTS}): about 35 min from home with traffic, leaving now."
    )
    looked_up = "SELECT COUNT(*) FROM geocodes WHERE query_key LIKE '%parent%'"
    assert scenario.app.db.scalar(looked_up) == 0  # never sent to the map


async def test_a_named_place_with_no_address_asks_and_isnt_guessed(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.place("parent's house", 39.437, -121.593)
    result = await ask(scenario, "Erin", "", "parent's house")
    assert result.startswith("Not sure where 'parent's house' is")
    looked_up = "SELECT COUNT(*) FROM geocodes WHERE query_key LIKE '%parent%'"
    assert scenario.app.db.scalar(looked_up) == 0  # never sent to the map


async def test_a_vague_place_found_far_away_is_checked(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.place("The Big Barn", 39.437, -121.593)
    result = await ask(scenario, "Erin", "", "The Big Barn")
    assert "km from home, which may be a different place of that name" in result


def safeways(fake_travel: FakeTravel) -> None:
    fake_travel.place("Safeway", 37.7, -89.2)  # the Pi's: the map's own answer, in Illinois
    fake_travel.spot("Safeway", "1 Far Ave, Oldtown", 37.80, -122.50)
    near = fake_travel.spot("Safeway", "570 Shore Blvd, Springfield", 37.71, -122.41)
    fake_travel.leg(HOME, near, 5)


async def test_bug_350_safeway_is_the_nearest_one_to_home(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    safeways(fake_travel)
    result = await ask(scenario, "Erin", "", "Safeway")
    assert result.startswith("To the nearest Safeway: about 5 min from home with traffic")
    assert "The nearest Safeway: 570 Shore Blvd, Springfield" in result
    assert "- Safeway, 1 Far Ave, Oldtown: about 35 min" in result  # "which Safeway?"
    assert "Never ask them which one" in result and "Illinois" not in result


async def test_an_event_at_safeway_is_timed_to_the_nearest(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    safeways(fake_travel)
    ready.add_event(ERIN, local(15), local(16), summary="Groceries", location="Safeway")
    await scenario.run_periodic("calendar.busy")
    result = await ask(scenario, "Erin", "groceries", "")
    assert "The nearest Safeway to home: 570 Shore Blvd, Springfield" in result
    assert "About 5 min" in result
    await ask(scenario, "Erin", "groceries", "")
    assert fake_travel.count("near") == 1  # kept once found


async def test_an_event_made_at_safeway_has_its_address(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    safeways(fake_travel)
    scenario.primary.queue_tool_call(
        "add_calendar_event",
        {"title": "Groceries", "date": "2026-10-21", "start": "19:00", "end": "",
         "location": "Safeway", "calendar": "mine", "details": "", "unread": ""},
    )  # fmt: skip
    scenario.primary.queue_text("OK.")
    (card,) = await scenario.say("Erin", "I'm off to Safeway at 7 tonight")
    assert "Safeway, 570 Shore Blvd, Springfield" in card


async def test_a_saved_place_of_that_name_wins(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    safeways(fake_travel)
    fake_travel.place("7 Pine St, Springfield", 37.73, -122.43)
    scenario.app.db.execute(
        "INSERT INTO places (scope, name, address, aliases, created_at, updated_at) "
        "VALUES ('family', 'Safeway', '7 Pine St, Springfield', '', ?, ?)",
        ("2026-10-01T00:00:00+00:00", "2026-10-01T00:00:00+00:00"),
    )
    assert "To Safeway (7 Pine St, Springfield)" in await ask(scenario, "Erin", "", "Safeway")
    assert fake_travel.count("near") == 0


async def test_none_near_home_asks_for_the_town(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    assert "Ask which town it's in" in await ask(scenario, "Erin", "", "Wegmans")


async def test_a_kind_of_place_isnt_searched_for(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.spot("School", "5 Elm St, Springfield", 37.72, -122.42)
    ready.add_event(ERIN, local(15), local(16), summary="Concert", location="School")
    await scenario.run_periodic("calendar.busy")
    assert "Not sure where 'School' is" in await ask(scenario, "Erin", "concert", "")
    assert fake_travel.count("near") == 0


async def test_an_event_at_parents_house_times_the_drive_from_the_fact(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    """Bug #154: the event's location was "Parent's house"; leave at 2:50, the first time."""
    fake_travel.place(PARENTS, 37.75, -122.45)
    remember(scenario, f"Erin's parents' address is {PARENTS}.")
    ready.add_event(ERIN, local(15, 30), local(16, 55), summary="Tutor Gabriel (Illems)",
                    location="Parent's house")  # fmt: skip
    await scenario.run_periodic("calendar.busy")
    result = await ask(scenario, "Erin", "tutor gabriel", "")
    assert "leave around 2:55 pm" in result


async def test_a_private_partner_calendar_is_said_so(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    """#155's thread: Michael asked about tutoring "on Erin's calendar"."""
    result = await ask(scenario, "Husband", "tutoring", "")
    assert "Erin keeps calendar details private, so those events aren't matched by words" in result
    assert "whose 'partner' gives their next leave time today" in result  # F73c


# ----- F41c, bug #199: what Themi did, and when to leave, are in the reply -------------------

REQUEST_426 = (
    "We need to drop off our kid at my in-laws before we go to that appointment. Please add "
    "that to our calendar and recalculate the drive times (especially since we'll leave from "
    "my in-laws to go to the appointment)"
)


async def test_reply_426_says_the_new_event_and_not_the_old_answer_again(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    ready.add_event(ERIN, local(13), local(14), summary="ND psych in person",
                    location="Smile Dental")  # fmt: skip
    await scenario.run_periodic("calendar.busy")
    scenario.primary.queue_text("Leave at 12:25 PM.")
    assert await scenario.say("Erin", "What time do we need to leave?") == ["Leave at 12:25 PM."]
    scenario.primary.queue_tool_calls([
        ("add_calendar_event", {"title": "Drop off kid at in-laws", "date": "2026-10-21",
                                "start": "12:00", "end": "13:00", "location": "Next door",
                                "calendar": "mine", "details": "", "unread": ""}, None),
        ("drive_time", {"event": "", "address": "Smile Dental"}, None),
    ])  # fmt: skip
    scenario.primary.queue_text("Leave at 12:25 PM.")  # word for word the last answer
    replies = await scenario.say("Erin", REQUEST_426)
    assert replies == [
        "On your calendar: Drop off kid at in-laws, Wed 21 Oct, 12-1 pm (at Next door)."
    ]


async def test_drive_time_says_when_to_leave_and_get_ready_itself(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    erin = scenario.member("Erin")
    scenario.app.store.save_preferences(erin, erin.id, TravelPreferences, getting_ready_minutes=20)
    ready.add_event(ERIN, local(13), local(14), summary="ND psych in person",
                    location="Smile Dental")  # fmt: skip
    await scenario.run_periodic("calendar.busy")
    scenario.primary.queue_tool_call("drive_time", {"event": "ND psych", "address": ""})
    scenario.primary.queue_text('"Leave" at 12:25 PM.')  # the model cut it short
    replies = await scenario.say("Erin", "What time do we need to leave?")
    assert replies == [
        '"ND psych in person" at 1 pm: about 35 min with traffic. Leave around 12:25 pm; start '
        "getting ready around 12:05 pm."
    ]


async def test_a_drive_to_an_address_has_no_leave_line(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    scenario.primary.queue_tool_call("drive_time", {"event": "", "address": "Smile Dental"})
    scenario.primary.queue_text("About 35 minutes from home.")
    assert await scenario.say("Erin", "How far is Smile Dental?") == ["About 35 minutes from home."]


async def test_an_event_made_and_its_drive_both_said(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    scenario.primary.queue_tool_call(
        "add_calendar_event",
        {"title": "Dentist", "date": "2026-10-21", "start": "15:00", "end": "",
         "location": "Smile Dental", "calendar": "mine", "details": "", "unread": ""},
    )  # fmt: skip
    scenario.primary.queue_tool_call("drive_time", {"event": "dentist", "address": ""})
    scenario.primary.queue_text('"Added the dentist" at 3. "Leave" at 2:25.')
    replies = await scenario.say(
        "Erin", '"Put the dentist on my calendar today" at 3 at Smile Dental, and when do I leave?'
    )
    assert replies == [
        "On your calendar: Dentist, Wed 21 Oct, 3-4 pm (at Smile Dental).\n"
        '"Dentist" at 3 pm: about 35 min with traffic. Leave around 2:25 pm; start getting '
        "ready around 2:10 pm."
    ]


# ----- F41d, bug #199: a stop on the way; drives from where they'll be ----------------------

IN_LAWS = "790 La Para Ave, Palo Alto, CA 94306"


@pytest.fixture
def in_laws(scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel) -> FakeGcal:
    """Erin's in-laws (Husband's parents) on the map; home → in-laws 10 min, in-laws →
    Smile Dental 9 min, home → Smile Dental 35. ND psych at 1 pm at Smile Dental."""
    fake_travel.place(IN_LAWS, 37.75, -122.45)
    remember(scenario, f"Husband's parents live at {IN_LAWS}.")
    fake_travel.leg(HOME, IN_LAWS, 10)
    fake_travel.leg(IN_LAWS, "Smile Dental", 9)
    ready.add_event(ERIN, local(13), local(14), summary="ND psych in person",
                    location="Smile Dental")  # fmt: skip
    return ready


async def test_drive_time_from_the_in_laws(
    scenario: Scenario, in_laws: FakeGcal, fake_travel: FakeTravel
) -> None:
    await scenario.run_periodic("calendar.busy")
    scenario.primary.queue_tool_call(
        "drive_time", {"event": "ND psych", "address": "", "from": "in-laws"}
    )
    scenario.primary.queue_text('"Leave" at 12:51.')
    replies = await scenario.say("Erin", "When do we leave the in-laws for ND psych?")
    assert replies == [
        '"ND psych in person" at 1 pm: about 9 min from the in-laws (790 La Para Ave) with '
        "traffic. Leave there around 12:51 pm; start getting ready around 12:36 pm."
    ]
    assert (
        "About 9 min from the in-laws (790 La Para Ave) with traffic: leave there around "
        "12:51 pm" in tool_result(scenario)
    )


async def test_back_to_back_the_next_drive_is_from_the_first_place(
    scenario: Scenario, in_laws: FakeGcal
) -> None:
    in_laws.add_event(ERIN, local(12, 36), local(12, 51), summary="Drop off kid at in-laws",
                      location=IN_LAWS)  # fmt: skip
    assert await at(scenario, 12, 5) == []  # SLACK: up to 5 minutes early (F38b)
    assert await at(scenario, 12, 11) == [
        '"Drop off kid at in-laws" at 12:36 pm, about 10 min with traffic: leave around 12:26 pm.'
    ]
    assert len(await at(scenario, 12, 30)) == 1  # leave the in-laws 12:51, get ready 12:36
    assert (await at(scenario, 12, 36))[-1] == (
        '"ND psych in person" at 1 pm, about 9 min from Drop off kid at in-laws (790 La Para '
        "Ave) with traffic: leave there around 12:51 pm."
    )


async def test_rs1_the_leg_from_a_stop_takes_no_getting_ready(
    scenario: Scenario, in_laws: FakeGcal
) -> None:
    """RS1: getting ready is counted once, before leaving home. With 30 minutes of it, the
    leg from the in-laws used to come at 12:21, while they were still on the way there."""
    erin = scenario.member("Erin")
    scenario.app.store.save_preferences(erin, erin.id, TravelPreferences, getting_ready_minutes=30)
    in_laws.add_event(ERIN, local(12, 36), local(12, 51), summary="Drop off kid at in-laws",
                      location=IN_LAWS)  # fmt: skip
    assert await at(scenario, 11, 52) == [
        '"Drop off kid at in-laws" at 12:36 pm, about 10 min with traffic: leave around 12:26 pm.'
    ]
    assert len(await at(scenario, 12, 25)) == 1  # not while they're getting there
    assert (await at(scenario, 12, 31))[-1] == (
        '"ND psych in person" at 1 pm, about 9 min from Drop off kid at in-laws (790 La Para '
        "Ave) with traffic: leave there around 12:51 pm."
    )


async def test_two_hours_apart_its_from_home(scenario: Scenario, in_laws: FakeGcal) -> None:
    in_laws.add_event(ERIN, local(10, 30), local(10, 45), summary="Drop off kid at in-laws",
                      location=IN_LAWS)  # fmt: skip
    await at(scenario, 10, 30)
    assert (await at(scenario, 12, 10))[-1] == (
        '"ND psych in person" at 1 pm, about 35 min with traffic: leave around 12:25 pm.'
    )


async def test_reply_426_the_stop_is_timed_from_the_drives(
    scenario: Scenario, in_laws: FakeGcal, fake_travel: FakeTravel
) -> None:
    """The scenario: Michael's request, with the model calling add_calendar_event with
    `before` and no times. The stop is 12:36-12:51 pm, and the leave times follow."""
    await scenario.run_periodic("calendar.busy")
    scenario.primary.queue_tool_call(
        "add_calendar_event",
        {"title": "Drop off kid at in-laws", "date": "2026-10-21", "start": "", "end": "",
         "location": "in-laws", "calendar": "mine", "details": "", "unread": "",
         "before": "ND psych"},
    )  # fmt: skip
    scenario.primary.queue_text('"Leave" at 12:26.')
    replies = await scenario.say("Erin", REQUEST_426)
    assert replies == [
        f"On your calendar: Drop off kid at in-laws, Wed 21 Oct, 12:36-12:51 pm (at {IN_LAWS}).\n"
        "Leave home around 12:26 pm (start getting ready around 12:11 pm) to reach the in-laws "
        "by 12:36 pm (15 min there); leave there around 12:51 pm for ND psych in person at 1 pm."
    ]  # F80e: the minutes at the stop are said, so they can be corrected
    event = on_primary(in_laws)["Drop off kid at in-laws"]
    assert event["start"]["dateTime"] == local(12, 36)
    assert event["end"]["dateTime"] == local(12, 51)
    # The heads-ups follow the same chain: home at 12:11, the in-laws at 12:36.
    assert (await at(scenario, 12, 11))[-1].endswith("leave around 12:26 pm.")
    assert (await at(scenario, 12, 36))[-1] == (
        '"ND psych in person" at 1 pm, about 9 min from Drop off kid at in-laws (790 La Para '
        "Ave) with traffic: leave there around 12:51 pm."
    )


async def test_a_stop_whose_place_isnt_found_asks_and_adds_nothing(
    scenario: Scenario, in_laws: FakeGcal
) -> None:
    await scenario.run_periodic("calendar.busy")
    scenario.primary.queue_tool_call(
        "add_calendar_event",
        {"title": "Pick up cake", "date": "2026-10-21", "start": "", "end": "",
         "location": "Nowhere Bakery, Faraway", "calendar": "mine", "details": "",
         "unread": "", "before": "ND psych"},
    )  # fmt: skip
    scenario.primary.queue_text("What time should I put it at?")
    await scenario.say("Erin", "Add picking up the cake before ND psych")
    assert "the stop can't be timed" in tool_result(scenario)
    assert "Ask them what time" in tool_result(scenario)
    assert "Pick up cake" not in on_primary(in_laws)


# ----- F38b (bug #191): the leave heads-up breaks through everything --------------------


def sent_at(scenario: Scenario) -> list[datetime]:
    rows = scenario.app.db.query(
        "SELECT sent_at FROM outbox WHERE kind = 'travel' AND status = 'sent' ORDER BY id"
    )
    return [datetime.fromisoformat(r["sent_at"]).astimezone(PACIFIC) for r in rows]


def michaels_day(scenario: Scenario) -> None:
    """Busy Mon-Fri 9-5, quiet hours 21:30-08:00, the day's messages used up."""
    from datetime import time

    from themi.accounts import SYSTEM, BusyTime

    erin = scenario.member("Erin")
    scenario.app.store.update_settings(
        SYSTEM, erin.id, busy_times=[BusyTime((0, 1, 2, 3, 4), time(9), time(17))],
        quiet_start=time(21, 30), quiet_end=time(8),
    )  # fmt: skip
    scenario.app.db.execute("UPDATE members SET daily_limit = 0 WHERE id = ?", (erin.id,))


async def test_bug_191_the_heads_up_isnt_held_by_busy_times_or_the_limit(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    michaels_day(scenario)
    fake_travel.minutes = 17
    ready.add_event(ERIN, local(12), local(13), summary="Samuel", location="Smile Dental")
    await at(scenario, 11, 25)  # leave 11:43, getting ready from 11:28
    assert sent_at(scenario) == []  # F72a: found now, held until getting ready starts
    await at(scenario, 11, 28)
    assert sent_at(scenario) == [datetime(2026, 10, 21, 11, 28, tzinfo=PACIFIC)]
    assert any(t.startswith('"Samuel" at 12 pm') for t in scenario.inbox("Erin"))
    assert scenario.app.outbox.sent_today(scenario.member("Erin").id) == 0  # not counted
    await at(scenario, 17, 5)
    assert len(sent_at(scenario)) == 1  # nothing after noon


async def test_a_7_am_event_gets_its_heads_up_in_quiet_hours(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    michaels_day(scenario)
    fake_travel.minutes = 17
    ready.add_event(ERIN, local(7, day=22), local(8, day=22), summary="Run club",
                    location="Smile Dental")  # fmt: skip
    await at(scenario, 6, 25, day=22)  # getting ready from 6:28
    await at(scenario, 6, 28, day=22)  # F72a: held until then
    assert sent_at(scenario) == [datetime(2026, 10, 22, 6, 28, tzinfo=PACIFIC)]


async def test_a_paused_person_still_gets_it_on_time(scenario: Scenario, ready: FakeGcal) -> None:
    from themi.channels.pauses import EVERYTHING

    erin = scenario.member("Erin")
    scenario.app.outbox.pauses.pause(erin, EVERYTHING, datetime(2026, 10, 21, 20, tzinfo=PACIFIC))
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await at(scenario, 14, 10)
    assert sent_at(scenario) == [datetime(2026, 10, 21, 14, 10, tzinfo=PACIFIC)]


async def test_one_still_unsent_at_the_event_is_dropped(
    scenario: Scenario, ready: FakeGcal, fake_telegram: Any
) -> None:
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    fake_telegram.fail("sendMessage", times=1000)
    await at(scenario, 14, 10)
    assert sent_at(scenario) == []
    clock.advance(datetime(2026, 10, 21, 15, 1, tzinfo=PACIFIC) - clock.now())
    await scenario.app.outbox.flush()
    assert scenario.app.db.query("SELECT id FROM outbox WHERE kind = 'travel'") == []


async def test_first_seen_after_getting_ready_should_have_started(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.minutes = 17
    clock.advance(datetime(2026, 10, 21, 11, 33, tzinfo=PACIFIC) - clock.now())
    ready.add_event(ERIN, local(12), local(13), summary="Samuel", location="Smile Dental")
    assert await at(scenario, 11, 33) == [
        '"Samuel" at 12 pm, about 17 min with traffic: leave around 11:43 am, so start getting '
        "ready now."
    ]
    ready.add_event(ERIN, local(15), local(16), summary="Late", location="Smile Dental")
    assert (await at(scenario, 14, 50))[-1] == (
        '"Late" at 3 pm, about 17 min with traffic: time to head out.'
    )


async def test_across_a_day_every_heads_up_is_queued_in_time(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    from datetime import timedelta

    from themi_google.travel import SLACK

    fake_travel.minutes = 17
    starts = [(10, 1), (11, 0), (12, 2), (12, 59), (14, 3), (15, 4), (16, 30), (19, 11)]
    for hour, minute in starts:
        ready.add_event(ERIN, local(hour, minute), local(hour + 1, minute),
                        summary=f"Thing {hour}:{minute:02}", location="Smile Dental")  # fmt: skip
    for step in range(12 * 12):  # every 5 min from 9 am to 9 pm
        moment = datetime(2026, 10, 21, 9, tzinfo=PACIFIC) + timedelta(minutes=5 * step)
        clock.advance(moment - clock.now())
        await scenario.run_periodic("calendar.busy")
        await scenario.run_periodic("travel.heads_up")
    rows = scenario.app.db.query("SELECT text, created_at FROM outbox WHERE kind = 'travel'")
    assert len(rows) == len(starts)
    for (hour, minute), row in zip(
        starts, sorted(rows, key=lambda r: r["created_at"]), strict=True
    ):
        get_ready = datetime(2026, 10, 21, hour, minute, tzinfo=PACIFIC) - timedelta(minutes=32)
        queued = datetime.fromisoformat(row["created_at"])
        assert get_ready - SLACK <= queued <= get_ready, row["text"]


# ----- F73c (reply 682): "What about Erin's appointment?" is her leave time -----------------


async def ask_whose(scenario: Scenario, who: str, whose: str, said: str, **more: str) -> str:
    args = {"event": "", "address": "", "whose": whose, **more}
    scenario.primary.queue_tool_call("drive_time", args)
    scenario.primary.queue_text("That's when.")
    await scenario.say(who, said)
    return tool_result(scenario)


async def erins_appointment(scenario: Scenario, ready: FakeGcal) -> None:
    """Erin's 12:45 at Smile Dental (35 min with traffic: leave by 12:10), at 11:53."""
    ready.add_event(ERIN, local(12, 45), local(13, 30), summary="Primary Care with Dr. Crizer",
                    location="Smile Dental")  # fmt: skip
    clock.advance(datetime(2026, 10, 21, 11, 53, tzinfo=PACIFIC) - clock.now())
    await scenario.run_periodic("calendar.busy")


async def test_reply_682_a_private_partners_leave_time_without_details(
    scenario: Scenario, ready: FakeGcal
) -> None:
    await erins_appointment(scenario, ready)
    before = scenario.app.db.scalar("SELECT COUNT(*) FROM outbox")
    result = await ask_whose(scenario, "Husband", "partner", "What about Erin's appointment?")
    assert "Erin leaves by 12:10 pm for something at 12:45 pm (35 min drive);" in result
    assert "Erin's calendar details are private." in result
    assert "Primary Care" not in result and "Crizer" not in result
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM travel_headsups") == 0  # nothing kept
    kinds = [r["kind"] for r in scenario.app.db.query(
        "SELECT kind FROM outbox WHERE id > ?", (before,)
    )]  # fmt: skip
    assert "summary" not in kinds and "travel" not in kinds  # no day summary, no heads-up


async def test_reply_682_a_sharing_partners_leave_time_has_the_title(
    scenario: Scenario, ready: FakeGcal
) -> None:
    erin = scenario.member("Erin")
    scenario.app.store.save_preferences(
        erin, erin.id, CalendarPreferences, calendar_details="partner"
    )
    await erins_appointment(scenario, ready)
    result = await ask_whose(scenario, "Husband", "partner", "When does Erin have to leave?")
    assert "Erin leaves by 12:10 pm for Primary Care with Dr. Crizer at 12:45 pm" in result
    assert "private" not in result


async def test_reply_682_the_heads_ups_own_times_once_its_gone(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    await erins_appointment(scenario, ready)
    await at(scenario, 11, 56)  # the heads-up went (getting ready from 11:55)
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM travel_headsups") == 1
    fake_travel.minutes = 50  # the map would say otherwise now: the heads-up's times stand
    result = await ask_whose(scenario, "Husband", "partner", "When does Erin leave?")
    assert "Erin leaves by 12:10 pm" in result


async def test_reply_682_when_do_we_leave_gives_both(scenario: Scenario, ready: FakeGcal) -> None:
    await erins_appointment(scenario, ready)
    result = await ask_whose(scenario, "Husband", "both", "When do we have to leave today?")
    assert "You have nothing to leave for today that I can see." in result
    assert "Erin leaves by 12:10 pm for something at 12:45 pm" in result


async def test_reply_682_the_partners_plan_isnt_changed_from_here(
    scenario: Scenario, ready: FakeGcal
) -> None:
    await erins_appointment(scenario, ready)
    result = await ask_whose(scenario, "Husband", "partner", "Erin should be there at 12:30",
                             arrive_by="12:30")  # fmt: skip
    assert "Only Erin can change Erin's plan" in result and "nothing was changed" in result
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM travel_plans") == 0


async def test_reply_682_nothing_to_leave_for(scenario: Scenario, ready: FakeGcal) -> None:
    result = await ask_whose(scenario, "Husband", "partner", "When does Erin have to leave?")
    assert "Erin has nothing to leave for today that I can see." in result


async def test_f81e_a_drive_line_opens_with_the_title_quoted(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    from themi.channels.pda import find_demands

    ready.add_event(ERIN, local(13, 35), local(13, 50), summary="pick up ativan from pharmacy",
                    location="Smile Dental")  # fmt: skip
    await scenario.run_periodic("calendar.busy")
    scenario.primary.queue_tool_call("drive_time", {"event": "ativan", "address": ""})
    scenario.primary.queue_text("Leave at 12:45 PM.")
    replies = await scenario.say("Erin", "When do we leave for the pharmacy?")
    assert replies[0].startswith('"Pick up ativan from pharmacy" at 1:35 pm: about 35 min')
    assert find_demands(replies[0], 3) == []


async def test_f81e_an_added_event_title_starts_with_a_capital(
    scenario: Scenario, ready: FakeGcal
) -> None:
    from tests.scenarios.test_calendar_events import dentist, say

    await say(
        scenario,
        "Put pick up ativan from pharmacy on my calendar Tuesday at 3",
        "add_calendar_event",
        dentist(title="pick up ativan from pharmacy"),
    )
    from tests.scenarios.test_calendar_events import tool_result as told

    assert "Pick up ativan from pharmacy" in on_primary(ready), told(scenario)


async def f81h_from(scenario: Scenario, in_laws: FakeGcal, said: str) -> None:
    erin = scenario.member("Erin")
    scenario.app.store.save_preferences(erin, erin.id, TravelPreferences, getting_ready_minutes=30)
    in_laws.add_event(ERIN, local(12, 36), local(12, 51), summary="Drop off kid at in-laws",
                      location=IN_LAWS)  # fmt: skip
    await scenario.run_periodic("calendar.busy")
    scenario.primary.queue_tool_call(
        "drive_time", {"event": "ND psych", "address": "", "from": said}
    )
    scenario.primary.queue_text("Then.")
    await scenario.say("Erin", f"We'll go to ND psych from {said}")


async def test_f81h_a_start_said_as_the_stops_address_is_that_stop(
    scenario: Scenario, in_laws: FakeGcal
) -> None:
    """Michael's 5 Dec: `from: "555 Showers Dr"`, the pharmacy event's address, gave his
    heads-up the full getting ready and a wall card while they were out."""
    await f81h_from(scenario, in_laws, "790 La Para Ave")
    assert len(await at(scenario, 12, 25)) == 1  # not while they're getting there
    assert (await at(scenario, 12, 31))[-1] == (
        '"ND psych in person" at 1 pm, about 9 min from Drop off kid at in-laws (790 La Para '
        "Ave) with traffic: leave there around 12:51 pm."
    )
    row = scenario.app.db.one("SELECT away FROM travel_headsups WHERE title = 'ND psych in person'")
    assert row is not None
    assert row["away"] == 1


async def test_f81h_a_start_said_as_the_stops_title_is_as_before(
    scenario: Scenario, in_laws: FakeGcal
) -> None:
    await f81h_from(scenario, in_laws, "Drop off kid")
    assert len(await at(scenario, 12, 25)) == 1
    assert "leave there around 12:51 pm" in (await at(scenario, 12, 31))[-1]
