"""F77a (Michael, 4 Dec, from the household mock-up: "Go with the shared track"): Today's card
on the wall is one track for the rest of the day, from the top of the hour to the day's end.
Every row's events that haven't ended share it in their row's colour, with whose initial;
ones at the same time go in lanes. The Day view keeps its rows. Wednesday 21 October 2026,
Los Angeles."""

from __future__ import annotations

import re

import pytest
from pydantic import ValidationError

from tests.fakes.gcal_api import FakeGcal
from tests.integration.test_session_page_browser import CHROME, page_in_chrome
from tests.integration.test_wall_landscape_browser import box, drawn
from tests.integration.test_wall_screen import ROWS, at, calendar, event, screen, share
from tests.integration.test_wall_today_line import today_card
from tests.scenarios.harness import Scenario
from tests.scenarios.test_travel import local
from tests.scenarios.test_triage import ERIN
from themi.accounts import SYSTEM, Role
from themi_home.wall_view import WallSettings, WallView, lay_out_today

__all__ = ["calendar"]

AFTERNOON = [
    event("m1", "Dentist", at(10), at(11)),  # ended
    event("m2", "Shift", at(12), at(18)),  # under way
    event("m1", "Piano", at(17), at(17, 30)),
    event("m2", "Swim", at(17, 30), at(18, 30)),  # touches Piano: no overlap
    event("family", "Pizza night", at(18, 30), at(19, 30)),
    event("m1", "Gym", at(19), at(20)),  # overlaps Pizza night
]


def test_the_track_is_the_rest_of_today_from_the_top_of_the_hour() -> None:
    line = lay_out_today(at(15, 40), ROWS, AFTERNOON, [])
    track = line.track
    assert track is not None
    assert (track.start, track.end) == (at(15), line.end) == (at(15), at(21))
    assert [t.label for t in track.ticks][:2] == ["3 pm", "4 pm"]  # hourly: six hours
    assert [b.title for b in track.blocks] == ["Shift", "Piano", "Swim", "Pizza night", "Gym"]
    shift = track.blocks[0]
    assert shift.x == 0.0 and shift.when == "noon\u20136 pm"  # clipped, its own time kept
    assert track.now == 11.11  # 40 minutes of six hours


def test_events_at_once_go_in_lanes_and_touching_ones_dont() -> None:
    track = lay_out_today(at(15, 40), ROWS, AFTERNOON, []).track
    assert track is not None
    lanes = {b.title: b.lane for b in track.blocks}
    assert lanes == {"Shift": 0, "Piano": 1, "Swim": 1, "Pizza night": 0, "Gym": 1}
    assert track.lanes == 2


def test_each_block_says_whose_it_is() -> None:
    track = lay_out_today(at(15, 40), ROWS, AFTERNOON, []).track
    assert track is not None
    gym, pizza = track.blocks[4], track.blocks[3]
    assert (gym.name, gym.initial, gym.tone, gym.row) == ("Erin", "E", "p0", "m1")
    assert gym.label == "Erin: Gym, 7\u20138 pm"
    assert (pizza.name, pizza.initial, pizza.tone) == ("Family", "", "family")


def test_before_the_day_starts_the_track_is_the_whole_day() -> None:
    line = lay_out_today(at(7, 10), ROWS, AFTERNOON, [])
    assert line.track is not None and line.track.start == line.start == at(8)
    assert line.track.blocks[0].title == "Dentist"


def test_after_the_last_event_the_track_is_empty() -> None:
    line = lay_out_today(at(20, 30), ROWS, AFTERNOON, [])
    assert line.track is not None and line.track.blocks == ()
    assert line.track.lanes == 1


def test_a_day_views_line_has_no_track_and_keeps_its_rows() -> None:
    line = lay_out_today(at(15, 40), ROWS, AFTERNOON, [], live=False)
    assert line.track is None
    assert [r.key for r in line.rows] == ["m1", "m2", "family"]


def test_f85_fitted_the_track_ends_with_the_last_event_left() -> None:
    line = lay_out_today(at(15, 40), ROWS, AFTERNOON, [], fit=True)
    assert line.track is not None
    assert (line.track.start, line.track.end) == (at(15), at(20))  # Gym ends at 8
    gym = line.track.blocks[-1]
    assert gym.x + gym.width == 100.0  # no blank hour after it
    assert line.end == at(21)  # the whole day's line (the planner) isn't fitted


def test_f85_fitted_the_end_is_on_the_hour_and_inside_the_day() -> None:
    late = [event("m1", "Film", at(20), at(21, 40))]
    track = lay_out_today(at(19, 5), ROWS, late, [], fit=True).track
    assert track is not None and track.end == at(22)
    overnight = [event("m1", "Shift", at(20), at(6, day=22))]
    track = lay_out_today(at(19, 5), ROWS, overnight, [], fit=True).track
    assert track is not None and track.end == at(0, day=22)
    soon = [event("m1", "Call", at(15, 30), at(15, 50))]
    track = lay_out_today(at(15, 40), ROWS, soon, [], fit=True).track
    assert track is not None and (track.start, track.end) == (at(15), at(16))


def test_f85_fitted_with_nothing_left_the_hours_run_to_the_stop_time() -> None:
    track = lay_out_today(at(20, 30), ROWS, AFTERNOON, [], fit=True).track
    assert track is not None and track.blocks == () and track.end == at(21)


def test_f85_the_start_and_stop_times_are_the_tracks() -> None:
    line = lay_out_today(at(5), ROWS, AFTERNOON, [], starts=6, stops=22)
    assert line.track is not None
    assert (line.track.start, line.track.end) == (at(6), at(22))
    assert (line.start, line.end) == (at(8), at(21))  # the planner keeps its own hours
    midnight = lay_out_today(at(15), ROWS, AFTERNOON, [], stops=24).track
    assert midnight is not None and midnight.end == at(0, day=22)


def test_f85_an_event_outside_the_times_still_shows() -> None:
    events = [event("m1", "Flight", at(6, 15), at(7)), event("m2", "Film", at(19), at(21, 30))]
    track = lay_out_today(at(5), ROWS, events, [], starts=9, stops=17).track
    assert track is not None
    assert (track.start, track.end) == (at(6), at(22))
    assert [b.title for b in track.blocks] == ["Flight", "Film"]


def test_f85_the_settings_defaults_and_choices() -> None:
    wall = WallSettings.model_validate({})
    assert (wall.today_starts, wall.today_stops, wall.today_fits) == ("8 am", "9 pm", True)
    with pytest.raises(ValidationError):
        WallSettings.model_validate({"today_starts": "3 pm"})


async def test_f85_the_wall_uses_the_settings(calendar: Scenario, fake_gcal: FakeGcal) -> None:
    share(calendar)
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist")
    await calendar.run_periodic("calendar.busy")

    def hours() -> tuple[int, int]:
        line = WallView(calendar.app.services).today_line()
        assert line is not None and line.track is not None
        return line.track.start.hour, line.track.end.hour

    def choose(**values: object) -> None:
        calendar.app.store.save_household(calendar.member("Erin"), WallSettings, **values)

    assert hours() == (9, 16)  # 9 am now; fitted unless turned off
    assert 'data-end="2026-10-21T16:00:00-07:00"' in today_card(await screen(calendar))
    choose(today_fits=False)
    assert hours() == (9, 21)
    choose(today_starts="11 am", today_stops="midnight")
    assert hours() == (11, 0)


async def test_the_card_is_one_track_with_initials(calendar: Scenario, fake_gcal: FakeGcal) -> None:
    share(calendar)
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist")
    fake_gcal.add_event(ERIN, local(15, 30), local(16, 30), summary="Call")
    await calendar.run_periodic("calendar.busy")
    card = today_card(await screen(calendar))
    assert card.count('class="tl-row') == 1 and 'class="tl-name"' not in card
    assert re.search(r'data-start="2026-10-21T09:00:00-07:00"', await screen(calendar))
    erin = calendar.member("Erin").id
    assert card.count(f'data-row="m{erin}"') == 2
    assert (
        '<span class="tl-who" aria-hidden="true">E</span><span class="tl-title">Dentist</span>'
        in card
    )
    assert 'aria-label="Erin: Call, 3:30\u20134:30 pm"' in card


async def test_nothing_left_today_says_so(calendar: Scenario, fake_gcal: FakeGcal) -> None:
    share(calendar)
    fake_gcal.add_event(ERIN, local(8), local(8, 30), summary="Early")
    await calendar.run_periodic("calendar.busy")
    card = today_card(await screen(calendar))  # 9 am: Early has ended
    assert '<p class="tl-none">Nothing else today</p>' in card
    assert 'class="tl-block' not in card


@pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")
async def test_six_people_take_one_line_on_the_frame(
    calendar: Scenario, fake_gcal: FakeGcal
) -> None:
    for name in ("Riley", "Jordan", "Casey", "Morgan"):
        calendar.app.store.create_member(SYSTEM, name, Role.MEMBER)
    share(calendar)
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist")
    await calendar.run_periodic("calendar.busy")
    page = await screen(calendar)
    member = calendar.member("Erin")
    async with page_in_chrome(calendar, member, "body", width=1080, height=1920) as tab:
        await drawn(tab, page)
        track = await box(tab, ".wall-today .tl")
        row = await box(tab, "#tl-track")
        # one line and its ticks, where seven rows (six people and Family) were ~19rem
        assert row["height"] < 45 and track["height"] < 80
