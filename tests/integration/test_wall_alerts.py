"""The wall's alerts (WA1 onwards): leaving from K4's heads-ups, read without a lookup.

Wednesday 21 October 2026 in Los Angeles. Erin's dentist is at 3 pm, 35 minutes away: the
heads-up goes at 2:10 ("leave around 2:25"), and the wall's card shows from then.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.travel import FakeTravel
from tests.fixtures.cookbook import load
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import web_client
from tests.integration.test_wall_screen import frame, screen, with_wall, words
from tests.scenarios.harness import Scenario
from tests.scenarios.test_triage import ERIN, link
from tests.unit.test_cook_tablet import alfredo, to_steps
from themi import clock
from themi.channels.outbox import TRAVEL_KIND, TRAVEL_MAP_KIND
from themi.core.calendar_view import CalendarPreferences
from themi.localtime import to_utc_iso
from themi_google.travel import TravelPreferences
from themi_home import keys
from themi_home.cooking import Cooking, Session
from themi_home.cooking_screen import FIRED_SHOWN, timers
from themi_home.wall_view import WallSettings, WallView

PACIFIC = ZoneInfo("America/Los_Angeles")
HOME = "12 Main St, Springfield"


def local(hour: int, minute: int = 0, day: int = 21) -> str:
    return datetime(2026, 10, day, hour, minute, tzinfo=PACIFIC).isoformat()


def when(hour: int, minute: int = 0) -> str:
    """That local time as the database keeps it (UTC)."""
    return to_utc_iso(datetime(2026, 10, 21, hour, minute, tzinfo=PACIFIC))


@pytest.fixture
async def leaving(
    family: SeededFamily,
    fake_telegram: FakeTelegram,
    fake_google: FakeGoogle,
    fake_gcal: FakeGcal,
    fake_travel: FakeTravel,
) -> AsyncIterator[Scenario]:
    """The wall, Erin's calendar linked, home saved, and the dentist on the map."""
    s = with_wall(family, fake_telegram, google=fake_google, gcal=fake_gcal, travel=fake_travel)
    await s.start()
    try:
        async with web_client(s) as site:
            await link(s, site, fake_google, "Erin", ERIN)
        fake_travel.place(HOME, 37.700, -122.400)
        fake_travel.place("Smile Dental", 37.780, -122.420)
        travel = s.app.services.maybe(keys.travel)
        assert travel is not None
        await travel.set_home(HOME)
        fake_travel.minutes = 35
        yield s
    finally:
        await s.stop()


def share(s: Scenario, name: str = "Erin") -> None:
    member = s.member(name)
    s.app.store.save_preferences(
        member, member.id, CalendarPreferences, calendar_details="partner", wall_details=True
    )


async def at(s: Scenario, hour: int, minute: int = 0, second: int = 0) -> None:
    """Move to that local time, read the calendar, and run the heads-up job."""
    target = datetime(2026, 10, 21, hour, minute, second, tzinfo=PACIFIC)
    clock.advance(target - clock.now())
    await s.run_periodic("calendar.busy")
    await s.run_periodic("travel.heads_up")


def cards(s: Scenario) -> list[tuple[str, str, str]]:
    return [(a.state, a.title, a.numerals) for a in WallView(s.app.services).alerts()]


async def test_the_card_comes_with_the_heads_up_and_counts_to_leave_by(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    share(leaving)
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await at(leaving, 14)
    assert cards(leaving) == []
    await at(leaving, 14, 10)  # the heads-up is sent, up to five minutes early
    await at(leaving, 14, 12, 20)
    assert cards(leaving) == [("ready", "Dentist at 3:00", "12:40")]
    await at(leaving, 14, 20, 50)
    assert cards(leaving) == [("almost", "Dentist at 3:00", "4:10")]
    await at(leaving, 14, 25)
    assert cards(leaving) == [("go", "Dentist at 3:00", "Time to go")]
    await at(leaving, 14, 28)
    assert cards(leaving) == [("behind", "Leaving now", "3:03")]
    await at(leaving, 15)
    assert cards(leaving) == []


async def test_bug_312_the_heads_up_waits_for_getting_ready(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    """F72a (bug #312, was F70a's bug #303): the job runs every 5 minutes and may find the
    heads-up four minutes before getting ready starts (2:10 here). The row is written then,
    but the message is held until 2:10, and the card starts at 2:10 with exactly 15:00."""
    share(leaving)
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await at(leaving, 14, 6)
    rows = leaving.app.db.query("SELECT sent_at, ready_from FROM travel_headsups")
    assert len(rows) == 1
    assert rows[0]["sent_at"] == when(14, 6)
    assert rows[0]["ready_from"] == when(14, 10)
    held = leaving.app.db.query("SELECT kind, send_after FROM outbox WHERE status = 'queued'")
    assert {r["kind"] for r in held} == {TRAVEL_KIND, TRAVEL_MAP_KIND}
    assert {r["send_after"] for r in held} == {when(14, 10)}
    await leaving.app.outbox.flush()
    assert not any(t.startswith('"Dentist" at 3 pm') for t in leaving.inbox("Erin"))
    assert WallView(leaving.app.services).alerts() == ()
    await at(leaving, 14, 10)
    await leaving.app.outbox.flush()
    assert any(t.startswith('"Dentist" at 3 pm') for t in leaving.inbox("Erin"))
    (alert,) = WallView(leaving.app.services).alerts()
    assert (alert.state, alert.numerals, alert.bar) == ("ready", "15:00", 100)
    assert alert.bar_from == "Ready from 2:10"


async def test_a_late_heads_up_goes_at_once_and_keeps_getting_ready(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    """F72a, F38b: first seen at 2:12, after getting ready should have started (2:10): it goes
    at once, and the card still starts at 2:10."""
    share(leaving)
    await at(leaving, 14, 11)
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await at(leaving, 14, 12)
    await leaving.app.outbox.flush()
    assert any("start getting ready now" in t for t in leaving.inbox("Erin"))
    rows = leaving.app.db.query("SELECT ready_from FROM travel_headsups")
    assert [r["ready_from"] for r in rows] == [when(14, 10)]


def family_calendar(s: Scenario, fake_gcal: FakeGcal) -> str:
    """Erin reads a Madicen Family calendar, and so does Husband (an account of his that
    reads only that): the household's calendar. Returns its id."""
    family = fake_gcal.add_calendar(ERIN, "Madicen Family")
    erin = int(s.app.db.scalar("SELECT id FROM linked_accounts WHERE member_id = ?",
                               (s.member("Erin").id,)))  # fmt: skip
    calendars = s.app.services.maybe(keys.calendars)
    assert calendars is not None
    calendars.choose(erin, [("primary", "primary"), (family, "Madicen Family")])
    s.app.db.execute(
        "INSERT INTO linked_accounts (member_id, provider, address, refresh_token, enabled, "
        "created_at) VALUES (?, 'google', 'husband@example.com', x'00', 0, ?)",
        (s.member("Husband").id, clock.now().isoformat()),
    )
    his = int(
        s.app.db.scalar("SELECT id FROM linked_accounts WHERE address = 'husband@example.com'")
    )
    s.app.db.execute(
        "INSERT INTO member_calendars (account_id, calendar_id, name) VALUES (?, ?, ?)",
        (his, family, "Madicen Family"),
    )
    return family


async def test_f70c_the_dot_is_the_family_calendars_and_says_so(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    """F70c (bug #306): the dot is the colour of the calendar the event is on, the same as its
    chip on the week ahead, and the calendar is named beside it. Here the family's calendar,
    though the heads-up went to Erin alone."""
    share(leaving)
    family = family_calendar(leaving, fake_gcal)
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental",
                        calendar=family)  # fmt: skip
    await at(leaving, 14, 12)
    view = WallView(leaving.app.services)
    (alert,) = view.alerts()
    assert (alert.tone, alert.calendar) == (view.together_tone(), "Madicen Family")
    part = words(await screen(leaving))
    assert "Madicen Family · Erin · 35 min drive with traffic" in part


async def test_f70c_a_persons_own_calendar_is_theirs(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    share(leaving)
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await at(leaving, 14, 12)
    view = WallView(leaving.app.services)
    (alert,) = view.alerts()
    assert (alert.tone, alert.calendar) == (view.tone_of(leaving.member("Erin")), "Erin")


async def test_f70c_an_old_heads_up_keeps_its_peoples_colour(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    """A heads-up sent before the calendar was recorded: the colour of whoever it went to."""
    share(leaving)
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await at(leaving, 14, 12)
    leaving.app.db.execute("UPDATE travel_headsups SET calendar_id = ''")
    view = WallView(leaving.app.services)
    (alert,) = view.alerts()
    assert (alert.tone, alert.calendar) == (view.tone_of(leaving.member("Erin")), "")


async def test_the_wall_never_looks_a_drive_up(
    leaving: Scenario, fake_gcal: FakeGcal, fake_travel: FakeTravel
) -> None:
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await at(leaving, 14, 10)
    routes = fake_travel.count("route")
    for _ in range(3):
        WallView(leaving.app.services).alerts()
    assert fake_travel.count("route") == routes


async def test_a_private_event_shows_the_leave_time_only(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await at(leaving, 14, 12)
    (alert,) = WallView(leaving.app.services).alerts()
    assert alert.title == "Leaving at 2:25"
    assert "Dentist" not in repr(alert) and "Smile" not in repr(alert)


async def test_heads_ups_off_and_a_moved_or_gone_event_show_nothing(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    eid = fake_gcal.add_event(
        ERIN, local(15), local(16), summary="Dentist", location="Smile Dental"
    )
    await at(leaving, 14, 12)
    assert len(cards(leaving)) == 1
    erin = leaving.member("Erin")
    leaving.app.store.save_preferences(erin, erin.id, TravelPreferences, leave_heads_up=False)
    assert cards(leaving) == []
    leaving.app.store.save_preferences(erin, erin.id, TravelPreferences, leave_heads_up=True)
    fake_gcal.calendar(ERIN, ERIN).events[eid].update(  # type: ignore[union-attr]
        start={"dateTime": local(17)}, end={"dateTime": local(18)}
    )
    await at(leaving, 14, 13)
    assert cards(leaving) == []  # moved to 5 pm: the 3 pm heads-up's card has gone


async def test_a_heads_up_first_sent_late_starts_where_it_stands(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    share(leaving)
    await at(leaving, 14, 21)  # Themi was down: nothing sent yet
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await at(leaving, 14, 21, 30)
    assert cards(leaving) == [("almost", "Dentist at 3:00", "3:30")]


async def test_two_trips_the_sooner_leave_by_first(
    leaving: Scenario, fake_gcal: FakeGcal, fake_travel: FakeTravel
) -> None:
    share(leaving)
    fake_travel.place("Pharmacy", 37.710, -122.410)
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    fake_gcal.add_event(ERIN, local(15, 20), local(16), summary="Pharmacy", location="Pharmacy")
    await at(leaving, 14, 30)
    await at(leaving, 14, 31)
    shown = WallView(leaving.app.services).alerts()
    assert [(a.state, a.label) for a in shown] == [("behind", "Dentist at 3:00")]


async def test_rs1_the_leg_from_a_stop_gets_no_card(
    leaving: Scenario, fake_gcal: FakeGcal, fake_travel: FakeTravel
) -> None:
    """RS1: the leg that starts at a stop on the way isn't for anyone at home: no card for
    it, while its heads-up still goes to the phone."""
    share(leaving)
    fake_travel.place("Shell, 400 Oak St", 37.705, -122.405)
    fake_travel.leg(HOME, "Shell, 400 Oak St", 4)
    fake_travel.leg("Shell, 400 Oak St", "Smile Dental", 33)
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    fake_gcal.add_event(ERIN, local(14, 12), local(14, 27), summary="Get gas",
                        location="Shell, 400 Oak St")  # fmt: skip
    await at(leaving, 13, 58)
    assert cards(leaving) == [("ready", "Get gas at 2:12", "10:00")]
    await at(leaving, 14, 12)
    rows = leaving.app.db.query("SELECT title FROM travel_headsups ORDER BY rowid")
    assert [r["title"] for r in rows] == ["Get gas", "Dentist"]  # its heads-up went
    assert cards(leaving) == []  # they're at the pump: nobody home needs a countdown
    await at(leaving, 14, 28)
    assert cards(leaving) == []


# ----- RS6: a stop on the way on the card ------------------------------------------------


async def with_shell(s: Scenario, fake_gcal: FakeGcal, fake_travel: FakeTravel) -> None:
    """The dentist at 3; the Shell on Oak kept as gas on the way (4 + 33 min, 10 there)."""
    from themi.connectors.travel import Place
    from themi_google.route_stops import KeptStop

    fake_travel.place("Shell", 37.705, -122.405)
    fake_travel.leg(HOME, "Shell", 4)
    fake_travel.leg("Shell", "Smile Dental", 33)
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await at(s, 12)
    travel = s.app.services.maybe(keys.travel)
    assert travel is not None
    reader = s.app.services.maybe(keys.calendars)
    assert reader is not None
    erin = s.member("Erin")
    start = datetime(2026, 10, 21, 14, tzinfo=PACIFIC)
    (entry,) = [e for e in reader.entries(erin, start, start + timedelta(hours=3))]
    shell = KeptStop("gas", "Shell", "400 Oak St, Springfield", Place(37.705, -122.405), 10)
    travel.save_stop(erin, entry, shell)


async def test_rs6_the_card_names_the_stop_and_counts_it_when_behind(
    leaving: Scenario, fake_gcal: FakeGcal, fake_travel: FakeTravel
) -> None:
    share(leaving)
    await with_shell(leaving, fake_gcal, fake_travel)
    await at(leaving, 14)
    (card,) = WallView(leaving.app.services).alerts()
    assert (card.state, card.sub) == ("ready", "until we leave at 2:13")
    assert card.detail == "Erin · gas at Shell, Oak St on the way · 37 min drive with traffic"
    assert [b.label for b in card.buttons] == ["We're off", "Not going", "Skip gas"]
    await at(leaving, 14, 20)
    (card,) = WallView(leaving.app.services).alerts()
    assert card.state == "behind" and card.numerals == "3:07"  # 37 min + 10 at the pump
    assert card.sub == "gets you there around then with gas, 37 min drive with traffic"
    assert "Skip gas" in [b.label for b in card.buttons]


async def test_rs6_a_private_events_stop_isnt_named(
    leaving: Scenario, fake_gcal: FakeGcal, fake_travel: FakeTravel
) -> None:
    await with_shell(leaving, fake_gcal, fake_travel)
    await at(leaving, 14)
    (card,) = WallView(leaving.app.services).alerts()
    assert card.title == "Leaving at 2:13"
    assert card.detail == "Erin · a stop on the way · 37 min drive with traffic"
    assert "Shell" not in repr(card)
    assert [b.label for b in card.buttons][-1] == "Skip the stop"


async def test_rs6_skip_gas_times_the_direct_drive_again(
    leaving: Scenario, fake_gcal: FakeGcal, fake_travel: FakeTravel
) -> None:
    share(leaving)
    await with_shell(leaving, fake_gcal, fake_travel)
    await at(leaving, 14, 12)
    (card,) = WallView(leaving.app.services).alerts()
    async with web_client(leaving) as client:
        await frame(leaving, client)
        csrf = re.search(r'"X-CSRF-Token": "([^"]+)"', (await client.get("/wall")).text)
        assert csrf
        skipped = await client.post(
            "/wall/alert", data={"key": card.key, "answer": "skip_stop"},
            headers={"X-CSRF-Token": csrf.group(1)},
        )  # fmt: skip
    assert skipped.status_code == 200
    (card,) = WallView(leaving.app.services).alerts()
    assert (card.state, card.sub) == ("ready", "until we leave at 2:25")
    assert card.detail == "Erin · 35 min drive with traffic"
    texts = [r["text"] for r in leaving.app.db.query(
        "SELECT text FROM outbox WHERE kind = 'travel' ORDER BY id")]  # fmt: skip
    assert texts[-1] == (  # getting ready for the direct drive began at 2:10
        '"Dentist" at 3 pm, about 35 min with traffic: leave around 2:25 pm, so start getting '
        "ready now."
    )
    assert leaving.app.db.one("SELECT 1 FROM wall_alert_answers") is None


# ----- WA2: the card on the wall ---------------------------------------------------------


async def part(s: Scenario, client: httpx.AsyncClient) -> str:
    response = await client.get("/wall/part/alerts")
    assert response.status_code == 200
    return response.text


async def test_the_part_draws_each_state_and_ticks_from_the_servers_now(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    share(leaving)
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    async with web_client(leaving) as client:
        await frame(leaving, client)
        await at(leaving, 14)
        assert "wall-alert" not in await part(leaving, client)
        await at(leaving, 14, 12, 20)
        html = await part(leaving, client)
        assert 'class="wall-alert alert-leave alert-ready"' in html
        assert 'data-now="2026-10-21T14:12:20-07:00"' in html
        assert 'data-count="down" data-to="2026-10-21T21:25:00+00:00">12:40<' in html
        assert words(html).startswith("Time to get ready Dentist at 3:00 12:40 until we leave")
        assert 'data-w="84"' in html and 'data-sound="ready"' in html  # bug #287: time left
        assert 'data-bar-from="2026-10-21T21:10:00+00:00"' in html
        await at(leaving, 14, 20, 50)
        assert "alert-almost" in await part(leaving, client)
        await at(leaving, 14, 25)
        html = await part(leaving, client)
        assert "alert-go" in html and "Time to go" in html and "Not going" not in html
        await at(leaving, 14, 28)
        html = await part(leaving, client)
        assert "alert-behind" in html and "Leaving now" in html and 'data-sound="' not in html
        page = (await client.get("/wall")).text
        assert 'id="wall-alerts"' in page and "Leaving now" in page


async def test_a_tap_holds_on_every_frame(leaving: Scenario, fake_gcal: FakeGcal) -> None:
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await at(leaving, 14, 12)
    (alert,) = WallView(leaving.app.services).alerts()
    async with web_client(leaving) as one, web_client(leaving) as two:
        await frame(leaving, one)
        await frame(leaving, two)
        csrf = re.search(r'"X-CSRF-Token": "([^"]+)"', (await one.get("/wall")).text)
        assert csrf
        headers = {"X-CSRF-Token": csrf.group(1)}
        quiet = await one.post(
            "/wall/alert", data={"key": alert.key, "answer": "quiet"}, headers=headers
        )
        assert quiet.status_code == 200 and 'data-sound="' not in quiet.text
        html = await part(leaving, two)
        assert "alert-ready" in html and 'data-sound="' not in html  # still up, without sound
        off = await one.post(
            "/wall/alert", data={"key": alert.key, "answer": "off"}, headers=headers
        )
        assert "wall-alert" not in off.text
        assert "wall-alert" not in await part(leaving, two)
        nonsense = await one.post(
            "/wall/alert", data={"key": "x", "answer": "off"}, headers=headers
        )
        assert nonsense.status_code == 200
        assert leaving.app.db.one("SELECT 1 FROM wall_alert_answers WHERE alert_key = 'x'") is None


async def test_not_going_ends_it_and_nothing_is_sent(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await at(leaving, 14, 28)
    (alert,) = WallView(leaving.app.services).alerts()
    sent = len(leaving.inbox("Erin"))
    async with web_client(leaving) as client:
        await frame(leaving, client)
        csrf = re.search(r'"X-CSRF-Token": "([^"]+)"', (await client.get("/wall")).text)
        assert csrf
        await client.post(
            "/wall/alert", data={"key": alert.key, "answer": "not_going"},
            headers={"X-CSRF-Token": csrf.group(1)},
        )  # fmt: skip
    assert WallView(leaving.app.services).alerts() == ()
    await leaving.app.outbox.flush()
    assert len(leaving.inbox("Erin")) == sent


async def test_the_private_event_stays_private_on_the_page(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await at(leaving, 14, 12)
    async with web_client(leaving) as client:
        await frame(leaving, client)
        html = await part(leaving, client)
    assert "Leaving at 2:25" in html and "Dentist" not in html and "Smile" not in html


# ----- WA3: kitchen timers ---------------------------------------------------------------


@pytest.fixture
async def kitchen(family: SeededFamily, fake_telegram: FakeTelegram) -> AsyncIterator[Scenario]:
    """The wall and the cookbook: Erin cooking Alfredo Sauce, at its steps."""
    s = with_wall(family, fake_telegram)
    await s.start()
    try:
        load(s.app.services)
        yield s
    finally:
        await s.stop()


async def cooking_now(s: Scenario) -> tuple[Cooking, Session]:
    cooking = s.app.services.maybe(keys.cooking)
    assert cooking is not None and cooking.timers is not None
    session = cooking.get(await to_steps(s, cooking, {"jobs": []}))
    assert session is not None
    return cooking, session


async def test_a_running_timer_then_got_it_clears_it_on_the_cook_screen(
    kitchen: Scenario,
) -> None:
    cooking, session = await cooking_now(kitchen)
    erin = kitchen.member("Erin")
    assert cooking.timers is not None
    cooking.timers.start(erin, session, alfredo(cooking), "1", 10)
    clock.advance(timedelta(minutes=3, seconds=48))
    (card,) = WallView(kitchen.app.services).alerts()
    assert (card.state, card.title, card.numerals) == (
        "running", "Alfredo Sauce · Step 1", "6:12",
    )  # fmt: skip
    clock.advance(timedelta(minutes=6, seconds=12))
    await kitchen.run_jobs()
    async with web_client(kitchen) as client:
        await frame(kitchen, client)
        html = await part(kitchen, client)
        assert "alert-kitchen alert-up" in html and 'data-sound="kitchen"' in html
        assert "Kitchen time" in html and "10 minutes are up" in html
        key = re.search(r'data-alert="([^"]+)"', html)
        csrf = re.search(r'"X-CSRF-Token": "([^"]+)"', (await client.get("/wall")).text)
        assert key and csrf
        done = await client.post(
            "/wall/alert", data={"key": key.group(1), "answer": "got_it"},
            headers={"X-CSRF-Token": csrf.group(1)},
        )  # fmt: skip
        assert "wall-alert" not in done.text
    assert timers(cooking, session) == []  # gone from the cook screen too


async def test_cleared_on_the_cook_screen_or_cancelled_goes_from_the_wall(
    kitchen: Scenario,
) -> None:
    cooking, session = await cooking_now(kitchen)
    erin = kitchen.member("Erin")
    assert cooking.timers is not None
    first, _ = cooking.timers.begin(erin, session, alfredo(cooking), "1", 5)
    second, _ = cooking.timers.begin(erin, session, alfredo(cooking), "2", 20)
    clock.advance(timedelta(minutes=5))
    await kitchen.run_jobs()
    shown = WallView(kitchen.app.services).alerts()
    assert [(a.state, a.next_line) for a in shown] == [
        ("up", "Next: Alfredo Sauce · Step 2"), ("running", ""),
    ]  # fmt: skip
    assert cooking.timers.clear(erin.id, first)
    assert [a.state for a in WallView(kitchen.app.services).alerts()] == ["running"]
    assert cooking.timers.cancel(erin.id, second)
    assert WallView(kitchen.app.services).alerts() == ()


async def test_a_timer_nobody_taps_goes_after_two_hours(kitchen: Scenario) -> None:
    cooking, session = await cooking_now(kitchen)
    assert cooking.timers is not None
    cooking.timers.start(kitchen.member("Erin"), session, alfredo(cooking), "1", 5)
    clock.advance(timedelta(minutes=5))
    await kitchen.run_jobs()
    assert [a.state for a in WallView(kitchen.app.services).alerts()] == ["up"]
    clock.advance(FIRED_SHOWN)
    assert WallView(kitchen.app.services).alerts() == ()


# ----- WA4: the trills and the settings --------------------------------------------------


def settings(s: Scenario, **values: object) -> None:
    s.app.store.save_household(s.member("Erin"), WallSettings, **values)


async def test_the_card_names_its_trill_and_the_file_is_there(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist", location="Smile Dental")
    await at(leaving, 14, 12)
    async with web_client(leaving) as client:
        await frame(leaving, client)
        html = await part(leaving, client)
        assert 'data-sound="ready" data-sound-key="ready"' in html and "data-chirp" in html
        assert 'data-volume="1.0"' in html and "Tap for sound" not in html
        url = re.search(r'data-sound-url="([^"]+)"', html)
        chirp = re.search(r'data-got-it="([^"]+)"', html)
        assert url and chirp
        for found in (url, chirp):
            sound = await client.get(found.group(1))
            assert sound.status_code == 200 and len(sound.content) > 1000
        settings(leaving, alert_sounds="Kitchen only")
        html = await part(leaving, client)
        assert 'data-sound="' not in html and "data-chirp" not in html and "alert-ready" in html
        settings(leaving, alert_sounds="On", leave_alerts=False)
        assert "wall-alert" not in await part(leaving, client)


async def test_kitchen_alerts_can_be_switched_off(kitchen: Scenario) -> None:
    cooking, session = await cooking_now(kitchen)
    assert cooking.timers is not None
    cooking.timers.start(kitchen.member("Erin"), session, alfredo(cooking), "1", 10)
    assert len(WallView(kitchen.app.services).alerts()) == 1
    settings(kitchen, kitchen_alerts=False)
    assert WallView(kitchen.app.services).alerts() == ()


async def test_half_as_loud_at_night(kitchen: Scenario) -> None:
    settings(kitchen, bedtime="10:00")  # the clock starts at 9 am; morning routines at 8
    clock.advance(timedelta(hours=1, minutes=5))
    assert WallView(kitchen.app.services).screen().alert_volume == 0.5


async def test_the_trills_are_served_as_audio_where_the_system_doesnt_know_m4a(
    kitchen: Scenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    """WA5 (the frame played nothing): the Pi's container has no MIME type for .m4a, so the
    trills went out as application/octet-stream, which the frame's browser won't play."""
    import mimetypes

    import starlette.responses

    known = mimetypes.guess_type
    monkeypatch.setattr(
        starlette.responses,
        "guess_type",
        lambda url, strict=True: (None, None) if str(url).endswith(".m4a") else known(url, strict),
    )
    async with web_client(kitchen) as client:
        sound = await client.get("/static/home/audio/trills/kitchen.m4a")
    assert sound.status_code == 200
    assert sound.headers["content-type"] == "audio/mp4"


async def test_the_frame_says_whether_a_trill_played(
    kitchen: Scenario, caplog: pytest.LogCaptureFixture
) -> None:
    """WA5: the frame played nothing and nobody could see why; each try is now in the log."""
    async with web_client(kitchen) as client:
        await frame(kitchen, client)
        csrf = re.search(r'"X-CSRF-Token": "([^"]+)"', (await client.get("/wall")).text)
        assert csrf
        with caplog.at_level("INFO", logger="themi_home"):
            said = await client.post(
                "/wall/alert/sound",
                data={"sound": "kitchen", "outcome": "NotAllowedError", "detail": "x" * 500},
                headers={"X-CSRF-Token": csrf.group(1)},
            )
    assert said.status_code == 204
    (line,) = [r.getMessage() for r in caplog.records if "Wall sound" in r.getMessage()]
    assert line.startswith("Wall sound kitchen: NotAllowedError")
    assert len(line) < 260


async def test_a_running_timer_has_no_tap_for_sound(kitchen: Scenario) -> None:
    """Bug #289 (WA5) put "Tap for sound" on every card whose sounds are on. Michael (22 Dec
    2026): the frame plays sound without it, so no card has it; its sounds are still on
    (data-chirp), and the first touch anywhere unlocks them."""
    cooking, session = await cooking_now(kitchen)
    assert cooking.timers is not None
    cooking.timers.start(kitchen.member("Erin"), session, alfredo(cooking), "1", 15)
    async with web_client(kitchen) as client:
        await frame(kitchen, client)
        html = await part(kitchen, client)
        assert "alert-running" in html and "data-sound=" not in html
        assert "data-chirp" in html and "Tap for sound" not in html
        assert "data-sound-unlock" not in html
