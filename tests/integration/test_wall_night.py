"""WL6: the wall by time of day, the night view, and the frame's app. The scenario's day is
Wednesday 21 October 2026, from 9 am, Los Angeles. Erin's quiet hours start at 21:30, so her
evening routine ends at 20:30."""

from __future__ import annotations

from datetime import time, timedelta

import httpx

from tests.fixtures.web import web_client
from tests.integration.test_wall_screen import column, frame, screen, step, task, wall, words
from tests.integration.test_wall_taps import tap
from tests.scenarios.harness import Scenario
from themi import clock
from themi.core import keys
from themi_home.wall_view import WallSettings, WallView

__all__ = ["wall"]  # the fixture


def at(s: Scenario, hour: int, minute: int = 0) -> None:
    """Move the clock to that time today (the scenario starts at 9 am)."""
    now = WallView(s.app.services).now()
    target = now.replace(hour=hour, minute=minute)
    clock.advance(target - now)


async def get(s: Scenario, path: str) -> httpx.Response:
    async with web_client(s) as client:
        await frame(s, client)
        return await client.get(path)


def routines(s: Scenario) -> None:
    step(s, "Erin", "Morning", "Walk dog")
    step(s, "Erin", "Afternoon", "Go for a run")
    step(s, "Husband", "Evening", "Take meds")


async def test_each_part_of_the_day_shows_its_own_routine(wall: Scenario) -> None:
    routines(wall)
    erin = f"m{wall.member('Erin').id}"
    morning = words(column(await screen(wall), erin))
    assert "Morning routine 🐕 Walk dog" in morning and "Go for a run" not in morning
    at(wall, 14)
    afternoon = words(column(await screen(wall), erin))
    assert "Afternoon routine 🏃 Go for a run" in afternoon and "Walk dog" not in afternoon
    at(wall, 19, 42)
    evening = await screen(wall)
    assert "Nothing set for this evening" in words(column(evening, erin))
    assert "Evening routine 💊 Take meds" in words(column(evening, f"m{wall.member('Husband').id}"))
    assert 'class="wall night"' not in evening


def night_words(page: str) -> str:
    return words(page[page.index('<section class="wall-night"') : page.index("</section>")])


async def test_after_bedtime_the_night_view_says_little(wall: Scenario) -> None:
    """The plan's mock-up at 11:33 pm, without its next day: F96 (Michael, 2026-12-16) took
    it off, as it made the day seem more daunting than it is."""
    routines(wall)
    at(wall, 23, 33)
    page = await screen(wall)
    assert 'class="wall night"' in page and 'data-night="1"' in page
    assert night_words(page) == (
        "11:33 PM Wednesday, October 21 Nothing needs doing now. "
        "Last call Husband Take meds "
        "Touch the screen to see everything."
    )
    assert "Walk dog" not in words(column(page, f"m{wall.member('Erin').id}"))


async def test_after_midnight_it_wakes_with_the_first_routine(wall: Scenario) -> None:
    routines(wall)
    clock.advance(timedelta(hours=16))  # 1 am Thursday
    page = await screen(wall)
    assert 'data-night="1"' in page and "Walk dog" not in night_words(page)
    clock.advance(timedelta(hours=7))  # 8 am
    page = await screen(wall)
    assert 'data-night="0"' in page and 'class="wall night"' not in page


def last_call(s: Scenario) -> list[str]:
    """The night screen's steps: "Take meds", or "Take meds, ticked"."""
    return [
        c.item.title + (", ticked" if c.item.done else "")
        for c in WallView(s.app.services).last_call()
    ]


async def test_f96_the_last_call_is_the_evenings_open_steps_from_bedtime(wall: Scenario) -> None:
    routines(wall)
    await task(wall, "Erin", "Vacuum", chore=True)  # a chore never is
    at(wall, 22, 59)
    assert last_call(wall) == []  # the wall still shows them itself
    at(wall, 23, 0)
    assert last_call(wall) == ["Take meds"]
    clock.advance(timedelta(hours=1))  # midnight, with the last chance off
    assert last_call(wall) == []
    erin = wall.member("Erin")
    wall.app.store.save_household(erin, WallSettings, last_chance_until="2 am")
    assert last_call(wall) == ["Take meds"]
    clock.advance(timedelta(hours=2))
    assert last_call(wall) == []


async def test_f105_every_open_step_is_there_under_its_persons_name(wall: Scenario) -> None:
    """Michael, 2026-12-20: F96 showed three at most, however many there were."""
    for title in ("Dishes", "Lunches", "Teeth", "Read"):
        step(wall, "Erin", "Evening", title)
    step(wall, "Husband", "Evening", "Take meds")
    at(wall, 23, 33)
    assert last_call(wall) == ["Dishes", "Lunches", "Teeth", "Read", "Take meds"]
    page = await screen(wall)
    assert "Last call Erin Dishes Lunches Teeth Read Husband Take meds Touch" in night_words(page)
    assert 'class="night-people night-scroll" data-people="2"' in page


async def test_f105_every_evening_routine_is_there_and_no_one_with_nothing_left(
    wall: Scenario,
) -> None:
    step(wall, "Erin", "Evening", "Dishes")
    evenings = wall.app.services.get(keys.routines)
    evenings.set(wall.member("Erin"), "Wind-down", time(21), time(22))
    step(wall, "Erin", "Wind-down", "Read")
    step(wall, "Husband", "Morning", "Walk dog")  # not an evening's: he has no column
    at(wall, 23, 33)
    assert last_call(wall) == ["Dishes", "Read"]
    night = night_words(await screen(wall))
    assert "Last call Erin" in night and night.count("Erin") == 1 and "Husband" not in night


async def test_f96_a_tap_ticks_the_evenings_step_and_a_second_unticks_it(wall: Scenario) -> None:
    dishes = step(wall, "Erin", "Evening", "Dishes")
    step(wall, "Erin", "Evening", "Teeth")
    erin = wall.member("Erin")
    wall.app.store.save_household(erin, WallSettings, last_chance_until="4 am")
    clock.advance(timedelta(hours=15, minutes=40))  # 12:40 am Thursday
    wednesday = WallView(wall.app.services).now().date() - timedelta(days=1)
    key = f"step-{dishes}-{wednesday.isoformat()}"
    ticks = wall.app.services.get(keys.routines)
    item = ticks.item(dishes)
    assert item is not None
    async with web_client(wall) as client:
        await frame(wall, client)
        answer = await tap(wall, client, key, part="night")
        assert 'aria-checked="true"' in answer.text and "<section" in answer.text
        assert ticks.ticked(item, wednesday)  # for the evening it's from
        assert last_call(wall) == ["Dishes, ticked", "Teeth"]
        await tap(wall, client, key, part="night")
        assert last_call(wall) == ["Dishes", "Teeth"]
        await tap(wall, client, key, part="night")
        await tap(wall, client, "step-999-2026-10-21", part="night")  # not one it shows
    clock.advance(timedelta(minutes=11))
    assert last_call(wall) == ["Teeth"]


async def test_the_bedtime_setting_moves_the_night(wall: Scenario) -> None:
    at(wall, 22, 30)
    assert 'data-night="0"' in await screen(wall)
    erin = wall.member("Erin")
    wall.app.store.save_household(erin, WallSettings, bedtime="22:00")
    assert 'data-night="1"' in await screen(wall)


async def test_the_night_part_refreshes_and_a_touch_wakes_it(wall: Scenario) -> None:
    at(wall, 23, 33)
    page = await screen(wall)
    assert 'hx-get="/wall/part/night" hx-trigger="every 60s"' in page
    part = await get(wall, "/wall/part/night")
    assert 'data-night="1"' in part.text and "<html" not in part.text
    assert "Touch the screen to see everything." in page


async def test_the_frame_installs_the_wall_as_its_own_app(wall: Scenario) -> None:
    page = await screen(wall)
    assert '<link rel="manifest" href="/wall/manifest.webmanifest">' in page
    manifest = (await get(wall, "/wall/manifest.webmanifest")).json()
    assert manifest["start_url"] == "/wall" and manifest["display"] == "fullscreen"
    assert manifest["orientation"] == "any" and manifest["scope"] == "/wall"  # WL10: it turns
    assert [i["sizes"] for i in manifest["icons"]] == ["192x192", "512x512"]
    worker = await get(wall, "/wall/sw.js")
    assert worker.headers["content-type"].startswith("text/javascript")
    assert worker.headers["Service-Worker-Allowed"] == "/wall"
    assert 'cache.match("/wall")' in worker.text


async def test_the_guide_says_how_to_set_the_frame_up(wall: Scenario) -> None:
    from tests.fixtures.web import sign_in

    async with web_client(wall) as phone:
        await sign_in(wall, phone, "Erin")
        page = await phone.get("/modules/wall")
    assert "Add to Home screen" in page.text and "Bedtime" in page.text
