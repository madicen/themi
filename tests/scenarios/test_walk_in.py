"""PW1 onwards: parking, the walk in and time to settle, after the drive (the Themi Parking and
Walk-in Plan).

Wednesday 21 October 2026 in Los Angeles; the dentist at 3 pm, 35 minutes from home.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import httpx
import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.travel import FakeTravel
from tests.scenarios.harness import Scenario
from tests.scenarios.test_travel import PACIFIC, at, local, tool_result
from tests.scenarios.test_travel import ready as ready
from tests.scenarios.test_triage import ERIN, link
from themi import clock
from themi.core import keys
from themi_google.travel import TravelHeadsUps, TravelPreferences, WalkIn

HUSBAND = "husband@gmail.com"


def travel(scenario: Scenario) -> TravelHeadsUps:
    found = scenario.app.services.maybe(keys.travel)
    assert isinstance(found, TravelHeadsUps)
    return found


def settle(scenario: Scenario, name: str, minutes: int) -> None:
    member = scenario.member(name)
    scenario.app.store.save_preferences(
        member, member.id, TravelPreferences, arrive_settle_minutes=minutes
    )


@pytest.fixture
async def shared(
    scenario: Scenario,
    ready: FakeGcal,
    fake_google: FakeGoogle,
    site: httpx.AsyncClient,
) -> str:
    """Both of them linked, both reading the family calendar (and their own)."""
    await link(scenario, site, fake_google, "Husband", HUSBAND)
    cid = ready.add_calendar(ERIN, "Madicen Family")
    ready._box(HUSBAND)[cid] = ready._box(ERIN)[cid]  # one calendar, shared
    db = scenario.app.db
    for name in ("Erin", "Husband"):
        account = db.scalar(
            "SELECT id FROM linked_accounts WHERE member_id = ?", (scenario.member(name).id,)
        )
        for calendar_id, label in (("primary", "primary"), (cid, "Madicen Family")):
            db.execute(
                "INSERT INTO member_calendars (account_id, calendar_id, name) VALUES (?, ?, ?)",
                (account, calendar_id, label),
            )
    account = db.scalar(
        "SELECT id FROM linked_accounts WHERE member_id = ?", (scenario.member("Erin").id,)
    )
    db.execute(
        "INSERT INTO calendars (account_id, name, calendar_id) VALUES (?, 'Madicen Family', ?)",
        (account, cid),
    )
    return cid


def sent_to(scenario: Scenario, name: str) -> list[str]:
    member = scenario.member(name)
    rows = scenario.app.db.query(
        "SELECT text FROM outbox WHERE kind = 'travel' AND member_id = ? ORDER BY id",
        (member.id,),
    )
    return [r["text"] for r in rows]


# ----- PW1: one walk-in for every leave time ----------------------------------------------


async def test_her_time_to_settle_moves_a_family_events_leave_time_for_both(
    scenario: Scenario, ready: FakeGcal, shared: str
) -> None:
    settle(scenario, "Erin", 5)
    ready.add_event(
        ERIN, local(15), local(16), summary="Dentist", location="Smile Dental", calendar=shared
    )
    await at(scenario, 13, 59)  # leave 2:20 (35 + 5), getting ready from 2:05, up to 5 early
    said = (
        '"Dentist" at 3 pm, about 35 min with traffic, plus 5 to settle in: leave around 2:20 pm.'
    )
    assert sent_to(scenario, "Erin") == [] and sent_to(scenario, "Husband") == []
    await at(scenario, 14)
    assert sent_to(scenario, "Erin") == [said]
    assert sent_to(scenario, "Husband") == [said]
    (leaving,) = travel(scenario).leavings(clock.now())
    assert leaving.leave_by == datetime(2026, 10, 21, 14, 20, tzinfo=PACIFIC)
    assert leaving.walk_minutes == 5 and set(leaving.names) == {"Erin", "Husband"}


async def test_a_personal_event_uses_its_persons_own(
    scenario: Scenario, ready: FakeGcal, shared: str
) -> None:
    settle(scenario, "Husband", 10)
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    assert await at(scenario, 14, 10) == [
        '"Dentist" at 3 pm, about 35 min with traffic: leave around 2:25 pm.'
    ]  # his 10 minutes aren't hers


async def test_the_largest_of_the_two_on_a_family_event(
    scenario: Scenario, ready: FakeGcal, shared: str
) -> None:
    settle(scenario, "Erin", 5)
    settle(scenario, "Husband", 8)
    ready.add_event(
        ERIN, local(15), local(16), summary="Dentist", location="Smile Dental", calendar=shared
    )
    await at(scenario, 14)
    assert sent_to(scenario, "Erin") == [
        '"Dentist" at 3 pm, about 35 min with traffic, plus 8 to settle in: leave around 2:17 pm.'
    ]


async def test_none_adds_no_words_and_drive_time_gives_the_breakdown(
    scenario: Scenario, ready: FakeGcal
) -> None:
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    settle(scenario, "Erin", 5)
    clock.advance(datetime(2026, 10, 21, 12, tzinfo=PACIFIC) - clock.now())
    await scenario.run_periodic("calendar.busy")
    scenario.primary.queue_tool_call("drive_time", {"event": "Dentist", "address": "", "from": ""})
    scenario.primary.queue_text("OK.")
    replies = await scenario.say("Erin", "When do we leave for the dentist?")
    assert replies[0].startswith(
        '"Dentist" at 3 pm: about 35 min with traffic, plus 5 to settle in. Leave around 2:20 pm;'
        " start getting ready around 2:05 pm."
    )
    assert "with traffic, 5 to settle: leave around 2:20 pm" in tool_result(scenario)


async def test_when_the_heads_up_comes_moves_with_it(scenario: Scenario, ready: FakeGcal) -> None:
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await scenario.run_periodic("calendar.busy")
    settle(scenario, "Erin", 5)
    hub = travel(scenario)
    when = await hub.heads_up_at(scenario.member("Erin"), "dentist", clock.now().date())
    assert when == datetime(2026, 10, 21, 14, 5, tzinfo=PACIFIC)


async def test_the_day_cards_lead_covers_it(scenario: Scenario, ready: FakeGcal) -> None:
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await at(scenario, 14, 10)  # the place is on the map now
    hub = travel(scenario)
    erin = scenario.member("Erin")
    reader = scenario.app.services.maybe(keys.calendars)
    assert reader is not None
    (entry,) = [
        e for e in reader.entries(erin, clock.now(), clock.now() + timedelta(hours=3))
        if e.title == "Dentist"
    ]  # fmt: skip
    drive = hub.rough_drive(erin, entry)
    assert drive is not None and hub.rough_lead(erin, entry) == drive
    settle(scenario, "Erin", 5)
    assert hub.rough_lead(erin, entry) == drive + 5


def test_the_words() -> None:
    assert WalkIn().words == "" and WalkIn().detail() == ""
    assert WalkIn(settle=5).words == ", plus 5 to settle in"
    assert WalkIn(place=6).words == ", plus 6 to park and get in"
    assert WalkIn(place=6, settle=5).words == ", plus 11 to park, get in and settle"
    assert WalkIn(place=6, settle=5).detail() == ", 6 to park and walk in, 5 to settle"


async def test_setting_it_in_chat(scenario: Scenario, ready: FakeGcal) -> None:
    scenario.primary.queue_tool_call("set_time_to_settle", {"minutes": 5})
    scenario.primary.queue_text("Done.")
    await scenario.say("Erin", "I like 5 minutes to settle in when I get somewhere")
    erin = scenario.member("Erin")
    prefs = scenario.app.store.preferences(erin.id, TravelPreferences)
    assert prefs.arrive_settle_minutes == 5
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    assert await at(scenario, 14, 5) == [
        '"Dentist" at 3 pm, about 35 min with traffic, plus 5 to settle in: leave around 2:20 pm.'
    ]


# ----- PW2: parking minutes per place -----------------------------------------------------


def unknown(scenario: Scenario, name: str, minutes: int) -> None:
    member = scenario.member(name)
    scenario.app.store.save_preferences(
        member, member.id, TravelPreferences, unknown_walk_minutes=minutes
    )


async def parking(scenario: Scenario, name: str, said: str, **args: object) -> list[str]:
    scenario.primary.queue_tool_call(
        "set_place_parking", {"place": "", "minutes": -1, "note": "", "early": "", **args}
    )
    scenario.primary.queue_text("OK.")
    return await scenario.say(name, said)


async def test_said_for_a_place_counts_for_its_other_spelling(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.place("100 Smile Way, Springfield", 37.780, -122.420)  # Smile Dental's door
    await parking(scenario, "Erin", "parking at smile dental takes 7 minutes",
                  place="Smile Dental", minutes=7, note="lot behind the building")  # fmt: skip
    assert "7 min to park and walk in at Smile Dental" in tool_result(scenario)
    ready.add_event(
        ERIN, local(15), local(16), summary="Dentist", location="100 Smile Way, Springfield"
    )
    assert await at(scenario, 13, 59) == [  # getting ready from 2:03
        '"Dentist" at 3 pm, about 35 min with traffic, plus 7 to park and get in: leave around '
        "2:18 pm."
    ]


async def test_the_persons_default_where_nothing_is_known_and_said_beats_it(
    scenario: Scenario, ready: FakeGcal
) -> None:
    unknown(scenario, "Erin", 5)
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    ready.add_event(ERIN, local(18), local(19), summary="Dinner", location="Next town")
    texts = await at(scenario, 14, 5)
    assert texts == [
        '"Dentist" at 3 pm, about 35 min with traffic, plus 5 to park and get in: leave around '
        "2:20 pm."
    ]
    await parking(scenario, "Erin", "parking at smile dental is right at the door, 0",
                  place="Smile Dental", minutes=0)  # fmt: skip
    hub = travel(scenario)
    erin = scenario.member("Erin")
    reader = scenario.app.services.maybe(keys.calendars)
    assert reader is not None
    (entry,) = [
        e for e in reader.entries(erin, clock.now(), clock.now() + timedelta(hours=3))
        if e.title == "Dentist"
    ]  # fmt: skip
    place = await hub._place("Smile Dental")
    assert hub.walk_in(erin, entry, place) == WalkIn(0, 0)  # 0 is kept, not the default


async def test_a_family_event_somewhere_unknown_takes_the_largest_default(
    scenario: Scenario, ready: FakeGcal, shared: str
) -> None:
    unknown(scenario, "Erin", 5)
    ready.add_event(
        ERIN, local(15), local(16), summary="Dentist", location="Smile Dental", calendar=shared
    )
    await at(scenario, 14)
    expected = (
        '"Dentist" at 3 pm, about 35 min with traffic, plus 5 to park and get in: leave around '
        "2:20 pm."
    )
    assert sent_to(scenario, "Erin") == [expected] and sent_to(scenario, "Husband") == [expected]


def old_saved_place(scenario: Scenario, early: int = 10) -> int:
    """Smile Dental saved before PW2, with "arrive early" (maybe for parking)."""
    from themi.standard.places import Places

    places = Places(scenario.app.db)
    saved = places.save(
        scenario.member("Erin"), "Smile Dental", "200 Smile Way", arrive_early=early
    )
    scenario.app.db.execute("UPDATE places SET early_check = '' WHERE id = ?", (saved.id,))
    return saved.id


def questions(scenario: Scenario) -> list[tuple[str, str]]:
    rows = scenario.app.db.query(
        "SELECT o.text, m.name FROM outbox o JOIN members m ON m.id = o.member_id "
        "WHERE o.kind = 'parking_question' ORDER BY o.id"
    )
    return [(r["name"], r["text"]) for r in rows]


async def ask_at(scenario: Scenario, hour: int, minute: int = 0, day: int = 21) -> None:
    clock.advance(datetime(2026, 10, day, hour, minute, tzinfo=PACIFIC) - clock.now())
    await scenario.run_periodic("travel.ask_parking")
    await scenario.app.outbox.flush()


async def test_an_old_arrive_early_is_asked_about_once(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.place("200 Smile Way", 37.780, -122.420)
    old_saved_place(scenario)
    await ask_at(scenario, 9, 30)
    assert questions(scenario) == []  # the late morning
    await ask_at(scenario, 10)
    assert questions(scenario) == [
        ("Erin", "Smile Dental has “arrive 10 min early”. I now count parking "
                 "separately. Was that for parking?")
    ]  # fmt: skip
    await ask_at(scenario, 10, 30)
    await ask_at(scenario, 10, day=22)
    assert len(questions(scenario)) == 1


async def test_yes_moves_the_minutes_without_counting_them_twice(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.place("200 Smile Way", 37.780, -122.420)
    place_id = old_saved_place(scenario)
    await ask_at(scenario, 10)
    await parking(scenario, "Erin", "yes, that was for parking", place="Smile Dental",
                  early="for_parking")  # fmt: skip
    assert "10 min to park and walk in at Smile Dental" in tool_result(scenario)
    row = scenario.app.db.one("SELECT arrive_early, early_check FROM places WHERE id = ?",
                              (place_id,))  # fmt: skip
    assert row is not None and (row["arrive_early"], row["early_check"]) == (0, "done")
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    assert await at(scenario, 13, 56) == [  # getting ready from 2:00
        '"Dentist" at 3 pm, about 35 min with traffic, plus 10 to park and get in: leave around '
        "2:15 pm."
    ]  # not 2:05: ten minutes, once


async def test_no_keeps_the_arrive_early(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.place("200 Smile Way", 37.780, -122.420)
    place_id = old_saved_place(scenario)
    await ask_at(scenario, 10)
    await parking(scenario, "Erin", "no, I just like being early", place="Smile Dental",
                  early="not_parking")  # fmt: skip
    row = scenario.app.db.one("SELECT arrive_early, early_check FROM places WHERE id = ?",
                              (place_id,))  # fmt: skip
    assert row is not None and (row["arrive_early"], row["early_check"]) == (10, "done")


async def test_the_places_page_shows_and_sets_parking(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel, site: httpx.AsyncClient
) -> None:
    from tests.fixtures.web import sign_in

    fake_travel.place("200 Smile Way", 37.780, -122.420)
    place_id = old_saved_place(scenario)
    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get("/knowledge")).text
    assert "If those 10 minutes were for parking" in page
    form = {"csrf": csrf, "name": "Smile Dental", "address": "200 Smile Way", "aliases": "",
            "hours": "", "note": "", "arrive_early": "0", "parking_minutes": "8"}  # fmt: skip
    await site.post(f"/places/{place_id}/edit", data=form)
    hub = travel(scenario)
    assert hub.parking_at("200 Smile Way") == (8, "said")
    page = (await site.get("/knowledge")).text
    assert "Parking and the walk in: 8 min" in page and "were for parking" not in page
    await site.post(f"/places/{place_id}/edit", data={**form, "parking_minutes": ""})
    assert hub.parking_at("200 Smile Way") is None


# ----- PW3: the map's guess -----------------------------------------------------------------


async def test_a_garage_near_the_dentist_is_the_guess_worked_out_once(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.lot("Oak St Garage", 37.7809, -122.420, garage=True)  # 100 m from Smile Dental
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    assert await at(scenario, 13, 59) == [
        '"Dentist" at 3 pm, about 35 min with traffic, plus 6 to park and get in: leave around '
        "2:19 pm."
    ]
    assert fake_travel.count("nearby") == 1 and fake_travel.count("overpass") == 0
    scenario.primary.queue_tool_call("drive_time", {"event": "Dentist", "address": "", "from": ""})
    scenario.primary.queue_text("OK.")
    await scenario.say("Erin", "When do we leave for the dentist?")
    assert "6 to park and walk in (a guess from the map)" in tool_result(scenario)
    assert fake_travel.count("nearby") == 1  # kept


async def test_nothing_nearby_is_the_persons_default_and_osm_is_asked_too(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    unknown(scenario, "Erin", 5)
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    assert (await at(scenario, 14, 5))[0].endswith(
        "plus 5 to park and get in: leave around 2:20 pm."
    )
    assert fake_travel.count("nearby") == 1 and fake_travel.count("overpass") == 1
    row = scenario.app.db.one("SELECT minutes, source, note FROM place_walkins")
    assert row is not None and (row["minutes"], row["source"], row["note"]) == (
        None,
        "",
        "no lot found nearby",
    )
    await at(scenario, 14, 30)
    assert fake_travel.count("nearby") == 1  # not looked for again


async def test_without_a_key_openstreetmap_finds_the_lot(
    scenario: Scenario,
    fake_google: FakeGoogle,
    fake_gcal: FakeGcal,
    fake_travel: FakeTravel,
    site: httpx.AsyncClient,
) -> None:
    fake_travel.use_tomtom = False
    hub = travel(scenario)
    hub.client = fake_travel.client()
    await link(scenario, site, fake_google, "Erin", ERIN)
    fake_travel.place("12 Main St, Springfield", 37.700, -122.400)
    fake_travel.place("Smile Dental", 37.780, -122.420)
    fake_travel.lot("Lot B", 37.7809, -122.420, osm=True)
    await hub.set_home("12 Main St, Springfield")
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    assert await at(scenario, 14, 12) == [
        '"Dentist" at 3 pm, about 25 min (a rough guess, without traffic), plus 4 to park and get '
        "in: leave around 2:31 pm."
    ]
    assert fake_travel.count("overpass") == 1 and fake_travel.count("nearby") == 0


async def test_a_failed_search_is_the_default_and_tried_again_the_next_day(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.fail("nearby", 500)
    fake_travel.lot("Oak St Garage", 37.7809, -122.420, garage=True)
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    assert (await at(scenario, 14, 10))[0].endswith("with traffic: leave around 2:25 pm.")
    assert scenario.app.db.query("SELECT 1 FROM place_walkins") == []  # nothing kept
    ready.add_event(ERIN, local(18), local(19), summary="Checkup", location="Smile Dental")
    await at(scenario, 17, 10)
    assert fake_travel.count("nearby") == 1  # not again the same day
    ready.add_event(ERIN, local(16, day=22), local(17, day=22), summary="Cleaning",
                    location="Smile Dental")  # fmt: skip
    assert (await at(scenario, 14, 59, day=22))[-1] == (  # a day after it failed
        '"Cleaning" at 4 pm, about 35 min with traffic, plus 6 to park and get in: leave around '
        "3:19 pm."
    )
    assert fake_travel.count("nearby") == 2


async def test_what_was_said_is_never_guessed_over(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.lot("Oak St Garage", 37.7809, -122.420, garage=True)
    await parking(scenario, "Erin", "parking at smile dental takes 3 minutes",
                  place="Smile Dental", minutes=3)  # fmt: skip
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    assert (await at(scenario, 14, 5))[0].endswith(
        "plus 3 to park and get in: leave around 2:22 pm."
    )
    assert fake_travel.count("nearby") == 0


# ----- PW4: asking about new places -----------------------------------------------------------

NEW_DENTIST = (
    "Tomorrow's Dentist is somewhere new to me (Smile Dental). If you know: about how long "
    "from parking to the door? Fine to skip. For now I'm allowing about 6 minutes, going by "
    "the map."
)


async def test_a_new_place_is_asked_about_and_the_answer_moves_the_heads_up(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.lot("Oak St Garage", 37.7809, -122.420, garage=True)
    ready.add_event(ERIN, local(15, day=22), local(16, day=22), summary="Dentist",
                    location="Smile Dental")  # fmt: skip
    await scenario.run_periodic("calendar.busy")
    await ask_at(scenario, 10)
    assert questions(scenario) == [("Erin", NEW_DENTIST)]
    assert NEW_DENTIST in scenario.inbox("Erin")
    garage = "the garage is across the street"
    await parking(scenario, "Erin", f"about 10, {garage}", place="Smile Dental", minutes=10,
                  note=garage)  # fmt: skip
    row = scenario.app.db.one("SELECT minutes, source, note FROM place_walkins")
    assert row is not None and (row["minutes"], row["source"], row["note"]) == (
        10,
        "said",
        "the garage is across the street",
    )
    assert await at(scenario, 13, 56, day=22) == [
        '"Dentist" at 3 pm, about 35 min with traffic, plus 10 to park and get in: leave around '
        "2:15 pm."
    ]
    await ask_at(scenario, 10, day=23)
    assert len(questions(scenario)) == 1  # never again for that place


async def test_one_question_a_day_soonest_first(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.place("Pediatrics", 37.750, -122.450)
    ready.add_event(ERIN, local(15, day=23), local(16, day=23), summary="Checkup",
                    location="Pediatrics")  # fmt: skip
    ready.add_event(ERIN, local(15, day=22), local(16, day=22), summary="Dentist",
                    location="Smile Dental")  # fmt: skip
    await scenario.run_periodic("calendar.busy")
    await ask_at(scenario, 10)
    await ask_at(scenario, 11)
    assert [text.split(" is ")[0] for _, text in questions(scenario)] == ["Tomorrow's Dentist"]
    await ask_at(scenario, 10, day=22)
    assert [text.split(" is ")[0] for _, text in questions(scenario)] == [
        "Tomorrow's Dentist",
        "Tomorrow's Checkup",
    ]
    assert "For now I'm not allowing any extra." in questions(scenario)[-1][1]


async def test_a_place_already_told_about_or_too_far_off_isnt_asked(
    scenario: Scenario, ready: FakeGcal
) -> None:
    await parking(scenario, "Erin", "parking at smile dental takes 3 minutes",
                  place="Smile Dental", minutes=3)  # fmt: skip
    ready.add_event(ERIN, local(15, day=22), local(16, day=22), summary="Dentist",
                    location="Smile Dental")  # fmt: skip
    ready.add_event(
        ERIN, local(15, day=26), local(16, day=26), summary="Far off", location="Pediatrics"
    )  # more than 3 days ahead
    await scenario.run_periodic("calendar.busy")
    await ask_at(scenario, 10)
    assert questions(scenario) == []


async def test_quiet_hours_hold_the_question(scenario: Scenario, ready: FakeGcal) -> None:
    erin = scenario.member("Erin")
    scenario.app.db.execute(
        "UPDATE members SET quiet_start = '09:00', quiet_end = '12:00' WHERE id = ?", (erin.id,)
    )
    unknown(scenario, "Erin", 5)
    ready.add_event(ERIN, local(15, day=22), local(16, day=22), summary="Dentist",
                    location="Smile Dental")  # fmt: skip
    await scenario.run_periodic("calendar.busy")
    await ask_at(scenario, 10)
    assert len(questions(scenario)) == 1
    asked = questions(scenario)[0][1]
    assert asked.endswith("For now I'm allowing 5 minutes.")
    assert asked not in scenario.inbox("Erin")
    clock.advance(datetime(2026, 10, 21, 12, 30, tzinfo=PACIFIC) - clock.now())
    await scenario.app.outbox.flush()
    assert asked in scenario.inbox("Erin")


def f82d_quiet(scenario: Scenario, start: str, end: str) -> None:
    erin = scenario.member("Erin")
    scenario.app.db.execute(
        "UPDATE members SET quiet_start = ?, quiet_end = ? WHERE id = ?", (start, end, erin.id)
    )


async def f82d_flush(scenario: Scenario, hour: int, minute: int = 0, day: int = 21) -> None:
    clock.advance(datetime(2026, 10, day, hour, minute, tzinfo=PACIFIC) - clock.now())
    await scenario.run_periodic("calendar.busy")
    await scenario.app.outbox.flush()


def f82d_sent(scenario: Scenario) -> list[str]:
    return [t for t in scenario.inbox("Erin") if "somewhere new to me" in t]


async def test_f82d_a_question_held_overnight_is_for_next_time(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    """The Pi's 5 Dec: asked at 10:16 for that afternoon, sent the next morning saying
    "Today's Pick up Allie" and "For now I'm allowing about 13 minutes"."""
    fake_travel.lot("Oak St Garage", 37.7809, -122.420, garage=True)
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await scenario.run_periodic("calendar.busy")
    f82d_quiet(scenario, "10:30", "09:00")
    await ask_at(scenario, 11)
    assert f82d_sent(scenario) == []
    await f82d_flush(scenario, 9, 30, day=22)
    assert f82d_sent(scenario) == [
        '"Dentist" on Wednesday was somewhere new to me (Smile Dental). If you know, for next '
        "time: about how long from parking to the door? Fine to skip."
    ]


async def test_f82d_held_a_few_hours_the_same_day_is_still_today(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_travel.lot("Oak St Garage", 37.7809, -122.420, garage=True)
    ready.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await scenario.run_periodic("calendar.busy")
    f82d_quiet(scenario, "10:30", "13:00")
    await ask_at(scenario, 11)
    await f82d_flush(scenario, 13, 30)
    (said,) = f82d_sent(scenario)
    assert said.startswith("Today's Dentist is somewhere new to me (Smile Dental).")
    assert "For now I'm allowing about 6 minutes" in said


async def test_f82d_said_before_it_goes_is_never_sent(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    ready.add_event(ERIN, local(15, day=22), local(16, day=22), summary="Dentist",
                    location="Smile Dental")  # fmt: skip
    await scenario.run_periodic("calendar.busy")
    f82d_quiet(scenario, "10:30", "13:00")
    await ask_at(scenario, 11)
    await parking(scenario, "Erin", "Parking at Smile Dental takes 4 minutes",
                  place="Smile Dental", minutes=4)  # fmt: skip
    await f82d_flush(scenario, 13, 30)
    assert f82d_sent(scenario) == []
    assert scenario.app.db.one("SELECT 1 FROM outbox WHERE kind = 'parking_question'") is None


async def test_f82d_a_deleted_events_question_goes_and_the_place_is_asked_again(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    first = ready.add_event(ERIN, local(15, day=22), local(16, day=22), summary="Dentist",
                            location="Smile Dental")  # fmt: skip
    await scenario.run_periodic("calendar.busy")
    f82d_quiet(scenario, "10:30", "13:00")
    await ask_at(scenario, 11)
    ready.delete_event(ERIN, first)
    await f82d_flush(scenario, 13, 30)
    assert f82d_sent(scenario) == []
    assert scenario.app.db.one("SELECT 1 FROM walk_in_asks WHERE kind = 'new'") is None
    ready.add_event(ERIN, local(15, day=24), local(16, day=24), summary="Cleaning",
                    location="Smile Dental")  # fmt: skip
    await scenario.run_periodic("calendar.busy")
    f82d_quiet(scenario, "22:00", "07:00")
    await ask_at(scenario, 10, day=22)
    assert any(t.startswith("Saturday's Cleaning is somewhere new") for t in f82d_sent(scenario))


def chats(scenario: Scenario) -> int:
    return len([r for r in scenario.primary.requests if r.op == "chat"])


async def f82e_asked(scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel) -> None:
    fake_travel.lot("Oak St Garage", 37.7809, -122.420, garage=True)
    ready.add_event(ERIN, local(15, day=22), local(16, day=22), summary="Dentist",
                    location="Smile Dental")  # fmt: skip
    await scenario.run_periodic("calendar.busy")
    await ask_at(scenario, 10)
    assert questions(scenario) == [("Erin", NEW_DENTIST)]


async def test_f82e_one_minute_after_the_question_is_its_answer(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    """Michael's "1 minute" (6 Dec 09:25) went to log_feedback with bug #329's text."""
    await f82e_asked(scenario, ready, fake_travel)
    before = chats(scenario)
    replies = await scenario.say("Erin", "1 minute")
    assert replies == [
        "Done: 1 min to park and walk in at Smile Dental. It counts from the next time to leave."
    ]
    assert chats(scenario) == before  # no model call
    row = scenario.app.db.one("SELECT minutes, source FROM place_walkins")
    assert row is not None
    assert (row["minutes"], row["source"]) == (1, "said")


async def test_f82e_more_than_a_number_goes_to_the_agent(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    await f82e_asked(scenario, ready, fake_travel)
    before = chats(scenario)
    await parking(scenario, "Erin", "about 10, the garage", place="Smile Dental", minutes=10,
                  note="the garage")  # fmt: skip
    assert chats(scenario) > before


async def test_f82e_a_number_long_after_the_question_goes_to_the_agent(
    scenario: Scenario, ready: FakeGcal, fake_travel: FakeTravel
) -> None:
    await f82e_asked(scenario, ready, fake_travel)
    clock.advance(timedelta(hours=13))
    before = chats(scenario)
    scenario.primary.queue_text("Sorry, a minute for what?")
    await scenario.say("Erin", "1 minute")
    assert chats(scenario) > before
    row = scenario.app.db.one("SELECT source FROM place_walkins")
    assert row is None or row["source"] != "said"
