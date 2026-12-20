"""F65m (Michael, 2026-11-28): "a setting to show the previous day's items like the evening
routine after midnight (until the specified time) as sort of a last chance". The scenario
starts Wednesday 21 October 2026, 9 am, Los Angeles; the husband's day ends at 4 am, Erin's
at midnight."""

from __future__ import annotations

import re
from datetime import date, datetime, time

import pytest
from pydantic import ValidationError

from tests.fixtures.web import web_client
from tests.integration.test_wall_screen import frame, step, task, wall
from tests.integration.test_wall_taps import tap
from tests.scenarios.harness import Scenario
from themi import clock
from themi.core import keys
from themi.standard.repeat import parse
from themi.standard.tasks import Task
from themi_home.wall_view import LAST_CHANCE, WallColumn, WallSettings, WallView

__all__ = ["wall"]  # the fixture

WED, THU = date(2026, 10, 21), date(2026, 10, 22)


async def move_to(s: Scenario, day: date, hour: int, minute: int = 0) -> None:
    target = datetime(
        day.year, day.month, day.day, hour, minute, tzinfo=WallView(s.app.services).tz()
    )
    clock.advance(target - clock.now())
    await s.run_periodic("tasks.schedules")


def hold(s: Scenario, until: str = "4 am") -> None:
    s.app.db.execute("UPDATE members SET day_ends = 4 WHERE id = ?", (s.member("Husband").id,))
    s.app.store.save_household(s.member("Erin"), WallSettings, last_chance_until=until)


def column(s: Scenario, name: str) -> WallColumn:
    member = s.member(name)
    return next(c for c in WallView(s.app.services).columns() if c.member_id == member.id)


def last_chance(s: Scenario, name: str) -> list[str]:
    """The open items in the column's Last chance strip; [] with none."""
    found = next((x for x in column(s, name).sections if x.title == LAST_CHANCE), None)
    return [i.title for i in found.items if not i.done] if found else []


async def wednesday_chore(s: Scenario, name: str, title: str) -> Task:
    board = s.app.services.get(keys.taskboard)
    who = s.member(name)
    made = await board.create(who, title, "physical", 2, nudge=False, assignee=who)
    return await board.set_schedule(made.id, who, repeat=parse("every Wednesday", WED))


def test_the_setting_is_off_by_default_and_takes_only_its_hours() -> None:
    assert WallSettings.model_validate({}).last_chance_until == "Off"
    chosen = WallSettings.model_validate({"last_chance_until": "2 am"})
    assert chosen.last_chance_until == "2 am"
    with pytest.raises(ValidationError):
        WallSettings.model_validate({"last_chance_until": "6 am"})


async def test_after_midnight_yesterdays_leftovers_are_a_last_chance(wall: Scenario) -> None:
    hold(wall)
    step(wall, "Erin", "Evening", "Brush teeth")
    step(wall, "Husband", "Evening", "Lock the door")
    await wednesday_chore(wall, "Erin", "Clean left bathroom")
    await move_to(wall, THU, 0, 40)
    erin = column(wall, "Erin")
    assert erin.sections[0].title == LAST_CHANCE
    assert erin.sections[0].sub == "from Wednesday"
    assert last_chance(wall, "Erin") == ["Brush teeth", "Clean left bathroom"]
    # His day is still Wednesday: the chore part is his Chores as ever, but the evening
    # routine has gone from his column after midnight too, so its steps are kept for him.
    assert last_chance(wall, "Husband") == ["Lock the door"]


async def test_a_ticked_step_and_chore_count_for_yesterday_on_time(wall: Scenario) -> None:
    hold(wall)
    brush = step(wall, "Erin", "Evening", "Brush teeth")
    bathroom = await wednesday_chore(wall, "Erin", "Clean left bathroom")
    await move_to(wall, THU, 0, 40)
    board = wall.app.services.get(keys.taskboard)
    assert any(r.missed and r.due_on == WED for r in board.runs(bathroom.id))
    async with web_client(wall) as client:
        await frame(wall, client)
        await tap(wall, client, f"step-{brush}-{WED.isoformat()}")
        response = await tap(wall, client, f"late-{bathroom.id}-{WED.isoformat()}")
    routines = wall.app.services.get(keys.routines)
    item = routines.item(brush)
    assert item is not None and routines.ticked(item, WED) and not routines.ticked(item, THU)
    runs = board.runs(bathroom.id)
    assert not any(r.missed for r in runs)
    (run,) = [r for r in runs if r.due_on == WED]
    assert run.on_time and run.done_by == wall.member("Erin").id
    assert board.get(bathroom.id).due_on == date(2026, 10, 28)  # next week's stays
    assert last_chance(wall, "Erin") == []
    # The strip's gone; the chore shows ticked, as anything done today does.
    assert re.search(r'class="wall-item done"[^>]*>', response.text)
    assert "Clean left bathroom" in response.text


async def test_the_strip_goes_at_the_hour(wall: Scenario) -> None:
    hold(wall, "2 am")
    step(wall, "Erin", "Evening", "Brush teeth")
    await move_to(wall, THU, 1, 59)
    assert last_chance(wall, "Erin") == ["Brush teeth"]
    await move_to(wall, THU, 2, 0)
    assert last_chance(wall, "Erin") == []


async def test_older_misses_arent_a_last_chance(wall: Scenario) -> None:
    hold(wall)
    await task(wall, "Erin", "Water the plants", due=date(2026, 10, 19), chore=True)
    await move_to(wall, THU, 0, 40)
    assert last_chance(wall, "Erin") == []


async def test_with_the_setting_off_nothing_changes(wall: Scenario) -> None:
    hold(wall, "Off")
    step(wall, "Erin", "Evening", "Brush teeth")
    await wednesday_chore(wall, "Erin", "Clean left bathroom")
    await move_to(wall, THU, 0, 40)
    assert all(s.title != LAST_CHANCE for c in WallView(wall.app.services).columns()
               for s in c.sections)  # fmt: skip


async def test_the_night_view_keeps_the_routine_not_the_chore(wall: Scenario) -> None:
    """F96: its last call is the evening's steps; it no longer counts what's left."""
    hold(wall)
    step(wall, "Erin", "Evening", "Brush teeth")
    await wednesday_chore(wall, "Erin", "Clean left bathroom")
    await move_to(wall, THU, 0, 40)
    night = WallView(wall.app.services).night()
    assert night is not None
    assert [c.item.title for c in night.last_call] == ["Brush teeth"]


async def test_f106_every_evening_routine_is_a_last_chance(wall: Scenario) -> None:
    """The night screen shows them all (F105); the columns it wakes to kept only the last."""
    hold(wall)
    evenings = wall.app.services.get(keys.routines)
    evenings.set(wall.member("Erin"), "Wind-down", time(21), time(22))
    step(wall, "Erin", "Morning", "Walk dog")  # not an evening's
    step(wall, "Erin", "Evening", "Brush teeth")
    step(wall, "Erin", "Wind-down", "Read")
    await move_to(wall, THU, 0, 40)
    assert last_chance(wall, "Erin") == ["Brush teeth", "Read"]
    assert [c.item.title for c in WallView(wall.app.services).last_call()] == [
        "Brush teeth",
        "Read",
    ]


async def test_a_shared_chore_is_a_last_chance_on_the_together_column(wall: Scenario) -> None:
    wall.app.store.save_household(wall.member("Erin"), WallSettings, last_chance_until="4 am")
    bins = await wednesday_chore(wall, "Erin", "Bring bins in")
    wall.app.db.execute("UPDATE tasks SET either = 1, shared = 1 WHERE id = ?", (bins.id,))
    await move_to(wall, THU, 0, 40)  # everyone's day ended at midnight: it's settled
    together = next(c for c in WallView(wall.app.services).columns() if c.member_id is None)
    assert together.sections[0].title == LAST_CHANCE
    assert [i.title for i in together.sections[0].items] == ["Bring bins in"]


async def test_the_wall_page_shows_the_strip(wall: Scenario) -> None:
    from tests.integration.test_wall_screen import screen

    hold(wall)
    bathroom = await wednesday_chore(wall, "Erin", "Clean left bathroom")
    await move_to(wall, THU, 0, 40)
    page = await screen(wall)
    assert re.search(
        r'<h3 class="wall-h-late">Last chance <span class="wall-h-sub">from Wednesday</span></h3>',
        page,
    )
    assert f'data-key="late-{bathroom.id}-{WED.isoformat()}"' in page
