"""VA9: the wall while everyone's away, and the pet-sitter's checklist. Wednesday 21 October
2026, 9 am, Los Angeles; the trip leaves at 10 today and is back Saturday 24th at 5 pm."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime, timedelta

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.tuya import FakeTuya
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import web_client
from tests.integration.test_wall_screen import frame, with_wall, words
from tests.scenarios.harness import Scenario
from tests.scenarios.test_trips import change, plan
from themi import clock
from themi.accounts import InvalidValue
from themi.core import keys
from themi_home.trips import TripsSettings


@pytest.fixture
async def wall(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_tuya: FakeTuya
) -> AsyncIterator[Scenario]:
    scenario = with_wall(family, fake_telegram, tuya=fake_tuya)
    await scenario.start()
    try:
        yield scenario
    finally:
        await scenario.stop()


async def away(s: Scenario, *, sitter: bool = False, animals_away: list[str] | None = None) -> None:
    s.primary.queue_tool_call("plan_trip", plan(leaves="today", back="the 24th", leave_at="10 am"))
    s.primary.queue_text("Planned.")
    await s.say("Erin", "We leave at 10 today, back Saturday")
    if sitter or animals_away:
        s.primary.queue_tool_call(
            "trip_update", change(sitter="yes" if sitter else "", animals_away=animals_away or [])
        )
        s.primary.queue_text("Changed.")
        await s.say("Erin", "A sitter's coming")
    await to(s, 21, 10, 10)


async def to(s: Scenario, day: int, hour: int, minute: int = 0) -> None:
    clock.advance(datetime(2026, 10, day, hour, minute, tzinfo=clock.now().tzinfo) - clock.now())
    await s.run_periodic("trips.tick")


async def part(s: Scenario) -> str:
    async with web_client(s) as client:
        await frame(s, client)
        return (await client.get("/wall/part/away", headers={"HX-Request": "true"})).text


async def tap(s: Scenario, item: str) -> str:
    async with web_client(s) as client:
        await frame(s, client)
        page = await client.get("/wall")
        csrf = page.text.split('"X-CSRF-Token": "')[1].split('"')[0]
        response = await client.post("/wall/sitter", data={"item": item, "csrf": csrf})
        assert response.status_code == 200
        return response.text


async def test_the_away_screen_says_when_theyre_back_and_asks_nothing(wall: Scenario) -> None:
    assert words(await part(wall)) == ""  # at home: the usual wall
    await away(wall)
    shown = words(await part(wall))
    assert shown.startswith("10:10 AM Wednesday, October 21 Back Saturday")
    assert "<form" not in await part(wall)  # no sitter: nothing to tap
    screen = wall.app.services.get(keys.trips).wall_screen(clock.now())
    assert screen is not None and not screen.coming_home


async def test_the_sitters_checklist_by_day_and_not_at_night(wall: Scenario) -> None:
    await away(wall, sitter=True)
    shown = words(await part(wall))
    for heading in ("Bird", "Dog", "Cat"):
        assert heading in shown
    assert "Walk, morning and evening" in shown and "Cover the cage at dusk" in shown
    await to(wall, 21, 20, 30)
    shown = words(await part(wall))
    assert "Back Saturday" in shown and "Walk, morning and evening" not in shown


async def test_ticks_are_the_days_and_reset_the_next(wall: Scenario) -> None:
    await away(wall, sitter=True)
    page = await tap(wall, "Dog|Let out midday")
    assert 'class="away-item done"' in page
    assert wall.app.db.scalar("SELECT COUNT(*) FROM sitter_ticks") == 1
    await to(wall, 22, 9)
    assert 'class="away-item done"' not in await part(wall)


async def test_the_sitter_can_only_tick_whats_on_the_list(wall: Scenario) -> None:
    await away(wall, sitter=True)
    await tap(wall, "Dog|Give him all the treats")
    await tap(wall, "Fish|Feed the fish")
    assert wall.app.db.scalar("SELECT COUNT(*) FROM sitter_ticks") == 0
    before = wall.app.store.household(TripsSettings).sitter_list
    await tap(wall, "Dog|Let out midday")
    assert wall.app.store.household(TripsSettings).sitter_list == before


async def test_editing_the_list_on_the_website_changes_the_columns(wall: Scenario) -> None:
    erin = wall.member("Erin")
    wall.app.store.save_household(erin, TripsSettings, sitter_list=(
        "Dog | Walk", "Rabbit | Hay and water", "Bird | Fresh water",
    ))  # fmt: skip
    await away(wall, sitter=True)
    shown = words(await part(wall))
    assert "Rabbit Hay and water" in shown and "Cat" not in shown
    with pytest.raises(InvalidValue):
        wall.app.store.save_household(erin, TripsSettings, sitter_list=("Just a line",))


async def test_an_animal_staying_elsewhere_has_no_column_and_two_errands(wall: Scenario) -> None:
    await away(wall, sitter=True, animals_away=["the bird"])
    shown = words(await part(wall))
    assert "Bird" not in shown and "Dog" in shown
    rows = wall.app.db.query(
        "SELECT t.title, t.due_on FROM trip_items i JOIN tasks t ON t.id = i.task_id "
        "WHERE i.key LIKE '%-Bird' ORDER BY i.rowid"
    )
    assert [(r["title"], r["due_on"]) for r in rows] == [
        ("Drop off the bird", "2026-10-21"),
        ("Pick up the bird", "2026-10-24"),
    ]
    status = wall.app.db.scalar("SELECT status FROM tasks WHERE title = 'Pick up the bird'")
    assert status == "open"  # still there once they've left


async def test_a_full_feeder_ticks_itself_and_the_evening_holds_whats_open(
    wall: Scenario, fake_tuya: FakeTuya
) -> None:
    from tests.fakes.tuya import ACCESS_ID, SECRET, payload
    from tests.scenarios.test_feeders import FEEDER

    fake_tuya.add_feeder(FEEDER, "Cat Feeder")
    status = payload("standard_low")
    next(p for p in status if p["code"] == "surplus_grain")["value"] = 60
    fake_tuya.statuses[FEEDER] = status
    await wall.app.services.get(keys.tuya).link(wall.member("Erin"), ACCESS_ID, SECRET, "us")
    await wall.run_periodic("devices.feeders")
    wall.app.store.save_household(wall.member("Erin"), TripsSettings, sitter_list=(
        "Cat | Feeders show food", "Cat | Fresh water",
    ))  # fmt: skip
    await away(wall, sitter=True)
    page = await part(wall)
    assert 'class="away-item done" disabled' in page  # the device's: not the sitter's to untick
    await to(wall, 21, 20, 10)
    held = wall.app.db.query("SELECT DISTINCT line FROM trip_held")
    assert [r["line"] for r in held] == ["The sitter didn't tick on Wednesday: fresh water (cat)."]
    morning = wall.app.services.get(keys.trips).morning_line(
        wall.member("Erin"), (clock.now() + timedelta(days=1)).date()
    )
    assert morning is not None and "The sitter ticked 1 of 2 yesterday." in morning
