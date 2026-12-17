"""RS3 onwards: a stop on the way to an event (the Themi Route Stops Plan).

Wednesday 21 October 2026 in Los Angeles; the dentist at 3 pm, 35 minutes from home.
"""

from __future__ import annotations

from datetime import datetime
from urllib.parse import parse_qs, urlsplit

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.search import FakeSearch
from tests.fakes.travel import FakeTravel
from tests.scenarios.harness import Scenario
from tests.scenarios.test_travel import HOME, PACIFIC, at, local, tool_result
from tests.scenarios.test_travel import ready as ready
from tests.scenarios.test_triage import ERIN
from themi import clock
from themi.accounts import SYSTEM
from themi.connectors.travel import Place
from themi.core import keys
from themi.core.calendar_view import Entry
from themi_google.route_stops import KeptStop, RouteStopSettings, StopPrefs
from themi_google.travel import TravelHeadsUps, TravelPreferences


def query(url: str) -> dict[str, list[str]]:
    return parse_qs(urlsplit(url).query)


def link_buttons(scenario: Scenario) -> list[dict]:
    return [
        b
        for p in scenario.telegram.calls("sendMessage")
        for row in (p.get("reply_markup") or {}).get("inline_keyboard", [])
        for b in row
        if b.get("url")
    ]


SHELL = KeptStop("gas", "Shell", "400 Oak St, Springfield", Place(37.705, -122.405), 10)


def travel(scenario: Scenario) -> TravelHeadsUps:
    found = scenario.app.services.maybe(keys.travel)
    assert isinstance(found, TravelHeadsUps)
    return found


def dentist(scenario: Scenario, name: str = "Erin", calendar: str = "primary") -> Entry:
    return Entry(
        member_id=scenario.member(name).id, title="Dentist", location="Smile Dental",
        starts_at=datetime(2026, 10, 21, 15, tzinfo=PACIFIC),
        ends_at=datetime(2026, 10, 21, 16, tzinfo=PACIFIC),
        all_day=False, video=False, source=None, calendar_id=calendar, event_id="dentist-1",
    )  # fmt: skip


def family_calendar(scenario: Scenario) -> str:
    db = scenario.app.db
    account = db.scalar(
        "SELECT id FROM linked_accounts WHERE member_id = ?", (scenario.member("Erin").id,)
    )
    db.execute(
        "INSERT INTO calendars (account_id, name, calendar_id) VALUES (?, 'Madicen Family', ?)",
        (account, "family@group"),
    )
    return "family@group"


async def test_a_personal_events_stop_is_its_persons(scenario: Scenario, ready: FakeGcal) -> None:
    hub = travel(scenario)
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    hub.save_stop(erin, dentist(scenario), SHELL)
    assert hub.kept_stop(erin, dentist(scenario)) == SHELL
    assert hub.kept_stop(husband, dentist(scenario, "Husband")) is None
    hub.save_stop(erin, dentist(scenario), None)
    assert hub.kept_stop(erin, dentist(scenario)) is None


async def test_a_family_events_stop_is_everyones(scenario: Scenario, ready: FakeGcal) -> None:
    hub = travel(scenario)
    cal = family_calendar(scenario)
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    hub.save_stop(erin, dentist(scenario, calendar=cal), SHELL)
    assert hub.kept_stop(husband, dentist(scenario, "Husband", cal)) == SHELL
    hub.save_stop(husband, dentist(scenario, "Husband", cal), None)  # "skip the gas"
    assert hub.kept_stop(erin, dentist(scenario, calendar=cal)) is None


async def test_the_stop_keeps_what_they_said_for_the_event(
    scenario: Scenario, ready: FakeGcal
) -> None:
    hub = travel(scenario)
    erin = scenario.member("Erin")
    hub._save_plan(erin, dentist(scenario), early=10)
    hub.save_stop(erin, dentist(scenario), SHELL)
    hub._save_plan(erin, dentist(scenario), origin="")
    assert hub._plan(erin, dentist(scenario)) == ("", 10)
    assert hub.kept_stop(erin, dentist(scenario)) == SHELL


async def test_whose_settings_an_event_uses(scenario: Scenario, ready: FakeGcal) -> None:
    hub = travel(scenario)
    cal = family_calendar(scenario)
    erin = scenario.member("Erin")
    scenario.app.store.save_household(
        SYSTEM, RouteStopSettings, gas_brands_preferred=("Costco",), minutes_at_the_pump=12
    )
    scenario.app.store.save_preferences(
        erin, erin.id, TravelPreferences, gas_brands_preferred=("Shell",)
    )
    assert hub.stop_prefs(erin, dentist(scenario)) == StopPrefs(("Shell",), (), 12)
    assert hub.stop_prefs(erin, dentist(scenario, calendar=cal)) == StopPrefs(("Costco",), (), 12)


# ----- RS4: timing through the stop ------------------------------------------------------


@pytest.fixture
def gas(scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel) -> FakeGcal:
    """The dentist at 3 on Erin's calendar; the Shell on Oak 4 min from home, 33 from there."""
    fake_travel.place("Shell", SHELL.place.lat, SHELL.place.lon)
    fake_travel.leg(HOME, "Shell", 4)
    fake_travel.leg("Shell", "Smile Dental", 33)
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    return ready


async def keep_shell(scenario: Scenario) -> None:
    await scenario.run_periodic("calendar.busy")
    hub = travel(scenario)
    erin = scenario.member("Erin")
    (entry,) = [e for e in hub_entries(scenario) if e.title == "Dentist"]
    hub.save_stop(erin, entry, SHELL)


def hub_entries(scenario: Scenario) -> list[Entry]:
    reader = scenario.app.services.maybe(keys.calendars)
    assert reader is not None
    start = datetime(2026, 10, 21, tzinfo=PACIFIC)
    return list(reader.entries(scenario.member("Erin"), start, start.replace(hour=23)))


async def test_the_heads_up_comes_earlier_and_names_the_stop(
    scenario: Scenario, gas: FakeGcal
) -> None:
    await keep_shell(scenario)
    assert await at(scenario, 13, 50) == []  # getting ready from 1:58 (up to 5 min early)
    assert await at(scenario, 13, 55) == [
        '"Dentist" at 3 pm, about 37 min with traffic plus gas at the Shell on Oak St: leave '
        "around 2:13 pm."
    ]
    row = scenario.app.db.one("SELECT * FROM travel_headsups")
    assert row is not None
    assert (row["stop_name"], row["stop_minutes"], row["drive_minutes"]) == (
        "Shell, Oak St",
        10,
        37,
    )


async def test_a_stop_added_after_the_heads_up_sends_a_new_one(
    scenario: Scenario, gas: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.minutes = 35
    assert (await at(scenario, 14, 6))[-1].endswith("leave around 2:25 pm.")
    await keep_shell(scenario)
    texts = await at(scenario, 14, 7)
    assert len(texts) == 2
    assert texts[-1] == (
        '"Dentist" at 3 pm, about 37 min with traffic plus gas at the Shell on Oak St: leave '
        "around 2:13 pm, so start getting ready now."
    )


async def test_a_failed_route_through_the_stop_is_an_estimate(
    scenario: Scenario, gas: FakeGcal, fake_travel: FakeTravel
) -> None:
    await keep_shell(scenario)
    fake_travel.fail("route", 500, times=5)
    texts = await at(scenario, 14, 20)
    assert "(a rough guess, without traffic) plus gas at the Shell on Oak St" in texts[-1]


async def test_drive_time_says_the_stop(scenario: Scenario, gas: FakeGcal) -> None:
    await keep_shell(scenario)
    clock.advance(datetime(2026, 10, 21, 12, tzinfo=PACIFIC) - clock.now())
    scenario.primary.queue_tool_call("drive_time", {"event": "Dentist", "address": "", "from": ""})
    scenario.primary.queue_text("OK.")
    replies = await scenario.say("Erin", "When do we leave for the dentist?")
    assert replies[0].startswith(
        '"Dentist" at 3 pm: about 37 min with traffic plus gas at the Shell on Oak St. Leave '
        "around 2:13 pm; start getting ready around 1:58 pm."
    )


async def test_skipping_the_stop_again_sends_the_direct_drive(
    scenario: Scenario, gas: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.minutes = 35
    await at(scenario, 14, 6)
    await keep_shell(scenario)
    await at(scenario, 14, 7)
    (entry,) = [e for e in hub_entries(scenario) if e.title == "Dentist"]
    travel(scenario).save_stop(scenario.member("Erin"), entry, None)
    texts = await at(scenario, 14, 8)
    assert len(texts) == 3 and texts[-1].endswith("leave around 2:25 pm.")


# ----- RS5: asking in chat ---------------------------------------------------------------


@pytest.fixture
def along(scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel) -> FakeGcal:
    """The dentist at 3, 35 min direct; the Shell on Oak 2 min out of the way (4 + 33), the
    Costco on Elm 5 (6 + 34). Noon."""
    shell = fake_travel.station("Shell", "400 Oak St", 37.705, -122.405, extra=2, brand="Shell")
    costco = fake_travel.station("Costco Gas", "9 Elm St", 37.72, -122.41, extra=5,
                                 brand="Costco")  # fmt: skip
    fake_travel.leg(HOME, shell, 4)
    fake_travel.leg(shell, "Smile Dental", 33)
    fake_travel.leg(HOME, costco, 6)
    fake_travel.leg(costco, "Smile Dental", 34)
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    clock.advance(datetime(2026, 10, 21, 12, tzinfo=PACIFIC) - clock.now())
    return ready


async def ask(scenario: Scenario, text: str, **args: object) -> list[str]:
    await scenario.run_periodic("calendar.busy")
    scenario.primary.queue_tool_call(
        "drive_time", {"event": "Dentist", "address": "", "from": "", **args}
    )
    scenario.primary.queue_text("OK.")
    return await scenario.say("Erin", text)


async def test_we_need_to_get_gas_on_the_way(scenario: Scenario, along: FakeGcal) -> None:
    replies = await ask(scenario, "We need to get gas on the way to the dentist", stop="gas")
    assert replies[0].startswith(
        "Gas at the Shell, 400 Oak St on the way: adds about 12 min (2 min out of the way, 10 "
        'at the pump). "Dentist" at 3 pm: about 37 min with traffic plus gas at the Shell on Oak '
        "St. Leave around 2:13 pm; start getting ready around 1:58 pm."
    )
    assert "<data" not in replies[0]


async def test_use_the_costco_instead(scenario: Scenario, along: FakeGcal) -> None:
    await ask(scenario, "We need gas on the way to the dentist", stop="gas")
    replies = await ask(scenario, "Use the Costco instead", stop="Costco")
    assert replies[0].startswith(
        "Gas at the Costco Gas, 9 Elm St on the way: adds about 15 min (5 min out of the way, "
        '10 at the pump). "Dentist" at 3 pm: about 40 min with traffic plus gas at the Costco Gas '
        "on Elm St. Leave around 2:10 pm"
    )


async def test_skip_the_gas(scenario: Scenario, along: FakeGcal) -> None:
    await ask(scenario, "We need gas on the way to the dentist", stop="gas")
    replies = await ask(scenario, "Skip the gas", stop="none")
    assert replies[0].startswith(
        'No gas stop on the way now. "Dentist" at 3 pm: about 35 min with traffic. Leave around '
        "2:25 pm"
    )


async def test_what_are_my_options(scenario: Scenario, along: FakeGcal) -> None:
    await ask(scenario, "What are my options for gas on the way?", stop="gas", options=True)
    result = tool_result(scenario)
    assert '<data source="stations along the way">' in result
    assert "- Shell, 400 Oak St: adds about 2 min, plus 10 at the pump" in result
    assert "- Costco Gas, 9 Elm St: adds about 5 min" in result
    erin = scenario.member("Erin")
    (entry,) = [e for e in hub_entries(scenario) if e.title == "Dentist"]
    assert travel(scenario).kept_stop(erin, entry) is None


async def test_nothing_within_the_limit_is_said_and_none_made_up(
    scenario: Scenario, along: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.stations.clear()
    await ask(scenario, "Gas on the way to the dentist", stop="gas")
    assert "No gas station within 8 min of the way to Dentist" in tool_result(scenario)


async def test_without_a_key_it_asks_for_a_station(
    scenario: Scenario, along: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.use_tomtom = False
    travel(scenario).client = fake_travel.client()
    await ask(scenario, "Gas on the way to the dentist", stop="gas")
    assert "needs the TomTom key" in tool_result(scenario)
    assert fake_travel.count("along_route") == 0


async def test_gas_before_an_event_isnt_an_event(scenario: Scenario, along: FakeGcal) -> None:
    await scenario.run_periodic("calendar.busy")
    scenario.primary.queue_tool_call(
        "add_calendar_event",
        {"title": "Get gas", "date": "2026-10-21", "start": "", "end": "",
         "location": "gas station", "calendar": "mine", "details": "", "unread": "",
         "before": "Dentist"},
    )  # fmt: skip
    scenario.primary.queue_text("OK.")
    await scenario.say("Erin", "We need to get gas before the dentist")
    assert "Use drive_time with event 'Dentist' and stop 'gas'" in tool_result(scenario)


async def test_heading_to_grandmas_needs_gas(
    scenario: Scenario, along: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.place("Grandma's, 5 Pine Rd", 37.79, -122.43)
    shell = "Shell, 400 Oak St"
    fake_travel.leg(HOME, shell, 4)
    fake_travel.leg(shell, "Grandma's, 5 Pine Rd", 33)
    await scenario.run_periodic("calendar.busy")
    scenario.primary.queue_tool_call(
        "add_calendar_event",
        {"title": "Going to Grandma's", "date": "2026-10-21", "start": "19:00", "end": "",
         "location": "Grandma's, 5 Pine Rd", "calendar": "mine", "details": "", "unread": "",
         "stop": "gas"},
    )  # fmt: skip
    scenario.primary.queue_text("OK.")
    replies = await scenario.say("Erin", "We're heading to Grandma's tonight, there by 7, need gas")
    assert "Go ahead" in replies[0]
    # F101c (bug #351): the station is on the card, and still there after the yes
    assert "\nGas at the Shell, 400 Oak St on the way: adds about" in replies[0]
    await scenario.tap("Erin", "Go ahead")
    texts = await at(scenario, 17, 55)  # 3 hours after the dentist: from home
    assert texts[-1] == (
        '"Going to Grandma\'s" at 7 pm, about 37 min with traffic plus gas at the Shell on Oak '
        "St: leave around 6:13 pm."
    )


async def test_bug_351_the_stations_address_just_after_the_start(
    scenario: Scenario, along: FakeGcal, fake_travel: FakeTravel
) -> None:
    await ask(scenario, "We need gas on the way to the dentist", stop="gas")
    assert "Stop on the way, kept with it: gas at Shell, 400 Oak St" in tool_result(scenario)
    clock.advance(datetime(2026, 10, 21, 15, 4, tzinfo=PACIFIC) - clock.now())
    await ask(scenario, "What's the address for the gas station?")
    result = tool_result(scenario)
    assert "Dentist started at 3 pm." in result and "gas at Shell, 400 Oak St" in result
    replies = await ask(scenario, "The Costco instead", stop="Costco")
    assert replies[0].startswith("Gas at the Costco Gas, 9 Elm St on the way")
    assert "Costco Gas, 9 Elm St" in travel(scenario).stop_line(
        scenario.member("Erin"),
        next(e for e in hub_entries(scenario) if e.title == "Dentist"),
    )


async def test_an_event_that_started_with_no_stop_says_so(
    scenario: Scenario, along: FakeGcal
) -> None:
    clock.advance(datetime(2026, 10, 21, 15, 4, tzinfo=PACIFIC) - clock.now())
    await ask(scenario, "When do I leave for the dentist?")
    assert "Dentist started at 3 pm, so there's no leave time" in tool_result(scenario)


# ----- F101e (bug #351): leaving now, a map link, nothing on the calendar ----------------


async def leave_now(scenario: Scenario, fake_travel: FakeTravel) -> list[str]:
    near = fake_travel.spot("Safeway", "570 Shore Blvd, Springfield", 37.71, -122.41)
    fake_travel.leg("Shell, 400 Oak St", near, 3)
    scenario.primary.queue_tool_call(
        "drive_time", {"event": "", "address": "Safeway", "from": "", "stop": "gas"}
    )
    return await scenario.say(
        "Erin", "If I leave now, where should I get gas, and which Safeway should I go to?"
    )


async def test_bug_351_leaving_now_with_gas_on_the_way(
    scenario: Scenario, along: FakeGcal, fake_travel: FakeTravel
) -> None:
    (said,) = await leave_now(scenario, fake_travel)  # one message, and no second model round
    assert said == (
        "Gas at the Shell, 400 Oak St on the way: adds about 12 min (2 min out of the way, 10 "
        "at the pump).\nTo the nearest Safeway, 570 Shore Blvd: about 7 min from home with "
        "traffic, plus 10 at the pump, leaving now."
    )
    (button,) = link_buttons(scenario)
    assert button["text"] == "Open in Maps"
    assert query(button["url"])["destination"] == ["Safeway, 570 Shore Blvd, Springfield"]
    assert query(button["url"])["waypoints"] == ["Shell, 400 Oak St"]
    db = scenario.app.db
    assert not db.query("SELECT 1 FROM travel_plans")  # nothing is kept, nothing to approve
    assert not db.query("SELECT 1 FROM pending_actions")


async def test_bug_351_a_map_link_for_the_drive_just_talked_about(
    scenario: Scenario, along: FakeGcal, fake_travel: FakeTravel
) -> None:
    scenario.primary.queue_tool_call("open_in_maps", {"event": "", "address": ""})
    scenario.primary.queue_text("")
    (asked,) = await scenario.say("Erin", "Give me a Google Maps link")
    assert asked == "Which place should the map open to?"
    await leave_now(scenario, fake_travel)
    scenario.primary.queue_tool_call("open_in_maps", {"event": "", "address": ""})
    (said,) = await scenario.say("Erin", "Give me a Google Maps link")
    assert said == "Safeway, 570 Shore Blvd, Springfield (by way of Shell, 400 Oak St)"
    first, second = link_buttons(scenario)
    assert first["url"] == second["url"]


async def test_a_map_link_for_an_event_goes_through_its_stop(
    scenario: Scenario, gas: FakeGcal
) -> None:
    await keep_shell(scenario)
    scenario.primary.queue_tool_call("open_in_maps", {"event": "dentist", "address": ""})
    await scenario.say("Erin", "Send me a map link for the dentist")
    (button,) = link_buttons(scenario)
    assert query(button["url"])["destination"] == ["Smile Dental"]
    assert query(button["url"])["waypoints"] == [f"{SHELL.name}, {SHELL.address}"]


async def test_bug_351_the_stations_address_may_be_searched_next(
    scenario: Scenario, along: FakeGcal, fake_travel: FakeTravel, fake_search: FakeSearch
) -> None:
    await leave_now(scenario, fake_travel)
    scenario.primary.queue_tool_call("search_web", {"query": "Safeway 570 Shore Blvd gas station"})
    scenario.primary.queue_text("The page doesn't say, so I couldn't confirm it.")
    await scenario.say("Erin", "Does that one have its own gas station?")
    assert fake_search.count("search") >= 1
