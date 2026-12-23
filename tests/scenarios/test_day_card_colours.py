"""DC14: the morning picture colours each event by its calendar, in the wall's colours, and
draws the titles bare; the message's words still name the family calendar."""

from __future__ import annotations

from tests.fakes.gcal_api import FakeGcal
from tests.integration.test_wall_screen import wall
from tests.scenarios.harness import Scenario
from tests.scenarios.test_day_summary import HUSBAND, linked
from tests.scenarios.test_morning_own_calendar import THU, at, both, family_bins, morning
from tests.scenarios.test_triage import ERIN
from themi.core import keys
from themi.core.colours import Colours, key_of
from themi_home.wall_columns import WallColumns

__all__ = ["both", "linked", "wall"]


async def _events(scenario: Scenario, linked: FakeGcal) -> dict[str, tuple[str, str]]:
    linked.add_event(ERIN, at(10).isoformat(), at(11).isoformat(), summary="Dentist")
    linked.add_event(HUSBAND, at(16, 30).isoformat(), at(17).isoformat(), summary="Tea Time!")
    await scenario.run_periodic("calendar.busy")
    family_bins(scenario)
    card = scenario.app.services.get(keys.drawings).day_card
    erin = scenario.member("Erin")
    events = card.events(erin, THU, card.start(erin, THU))
    return {e.title: (e.tone, e.whose) for e in events}


async def test_titles_are_bare_and_each_takes_its_calendars_colour(
    scenario: Scenario, both: FakeGcal
) -> None:
    events = await _events(scenario, both)
    assert events["Dentist"] == ("p0", "Erin")
    assert events["Take out Waste Bins"] == ("family", "Family")
    assert events["Tea Time!"] == ("p1", "Husband")
    assert not any("(" in title for title in events)


async def test_the_message_still_names_the_family_calendar(
    scenario: Scenario, both: FakeGcal
) -> None:
    await _events(scenario, both)
    (sent,) = await morning(scenario)
    assert "Take out Waste Bins (on the Madicen Family calendar)" in sent


async def test_a_colour_chosen_on_wall_frames_reaches_the_picture(
    scenario: Scenario, both: FakeGcal
) -> None:
    scenario.app.services.colour_source = WallColumns(scenario.app.db)  # as Wall does
    erin = scenario.member("Erin")
    Colours(scenario.app.services).choose(erin, {key_of(erin): "p4"})
    events = await _events(scenario, both)
    assert events["Dentist"] == ("p4", "Erin")
    members = scenario.app.store.list_members()
    layout = WallColumns(scenario.app.db).layout(members)
    assert {p.key: p.tone for p in layout}[key_of(erin)] == "p4"  # the wall's own column too


async def test_the_familys_own_wall_erin_rose_and_michael_green(
    scenario: Scenario, both: FakeGcal
) -> None:
    """The wall as the family chose it on the Pi (22 Dec): Michael first in green, Together,
    then Erin in rose. The picture follows the wall, not the household's order."""
    columns = WallColumns(scenario.app.db)
    scenario.app.services.colour_source = columns  # as the Wall module does
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    members = scenario.app.store.list_members()
    order = [key_of(husband), "together", key_of(erin)]
    tones = {key_of(husband): "p0", "together": "family", key_of(erin): "p1"}
    columns.save(husband, members, order, tones)
    events = await _events(scenario, both)
    assert events["Dentist"] == ("p1", "Erin")
    assert events["Tea Time!"] == ("p0", "Husband")
    assert events["Take out Waste Bins"] == ("family", "Family")


async def test_with_the_wall_on_its_columns_are_the_colours(wall: Scenario) -> None:
    """The Wall module plugs its columns in, so a colour chosen on Wall frames is everyone's."""
    erin = wall.member("Erin")
    colours = Colours(wall.app.services)
    assert colours.can_choose()
    colours.choose(erin, {key_of(erin): "p5"})
    assert Colours(wall.app.services).of(erin) == "p5"
