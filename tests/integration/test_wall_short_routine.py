"""BO6b: the audit's evening picture. While someone rests, their routine is its short version,
and the lunches are in the partner's evening, with nothing saying whose they were."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import timedelta

import pytest

from tests.fixtures.web import web_client
from tests.integration.test_wall_list_views import csrf
from tests.integration.test_wall_resting import col, rests
from tests.integration.test_wall_screen import EVENING, frame, screen, step, task, wall, words
from tests.scenarios.harness import Scenario
from themi import clock
from themi.core import keys
from themi.standard.burnout import Burnout
from themi.standard.burnout_partner import STEPS_BACK_TEXT
from themi.standard.routines import Routines
from themi_home.wall_view import REST_KEPT, WallView

__all__ = ["wall"]  # the fixture


def burnout(s: Scenario) -> Burnout:
    return s.app.services.get(keys.burnout)


def routines(s: Scenario) -> Routines:
    return s.app.services.get(keys.routines)


@pytest.fixture
async def evening(wall: Scenario) -> AsyncIterator[dict[str, int]]:
    ids = {
        title: step(wall, "Erin", "Evening", title)
        for title in ("Brush teeth", "Water by the bed", "Make the lunches", "Lay out clothes")
    }
    step(wall, "Husband", "Evening", "Cover the birdcage")
    clock.advance(EVENING)
    yield ids


async def test_the_short_column_and_the_lunches_in_the_others_evening(
    wall: Scenario, evening: dict[str, int]
) -> None:
    before = col(wall, await screen(wall), "Erin")
    assert "Lay out clothes" in before
    await rests(wall)
    page = await screen(wall)
    hers, his = col(wall, page, "Erin"), col(wall, page, "Husband")
    assert "Evening, the short version" in hers and REST_KEPT in hers
    assert "Brush teeth" in hers and "Water by the bed" in hers
    assert "lunches" not in hers and "Lay out clothes" not in hers
    assert "Make the lunches" in his and "Cover the birdcage" in his
    assert "Erin" not in his and "running on empty" not in words(page)
    (said,) = wall.inbox("Husband")
    assert "In your day for now: Make the lunches." in said

    async with web_client(wall) as client:  # ticked on his column, for the day
        await frame(wall, client)
        key = f"step-{evening['Make the lunches']}-{wall.today().isoformat()}"
        await client.post(
            "/wall/tap", data={"key": key}, headers={"X-CSRF-Token": await csrf(client)}
        )
        erins = wall.member("Erin").id
        full = words((await client.get(f"/wall/view/person/{erins}")).text)
        assert "Lay out clothes" in full and "short version" not in full  # the whole day
    item = routines(wall).item(evening["Make the lunches"])
    assert item is not None and routines(wall).ticked(item, wall.today())

    await burnout(wall).end(wall.member("Erin"))
    page = await screen(wall)
    assert "Lay out clothes" in col(wall, page, "Erin")
    assert "lunches" not in col(wall, page, "Husband") and "lunches" in col(wall, page, "Erin")


async def test_f114g_it_stays_until_the_night_while_a_step_is_open(wall: Scenario) -> None:
    """Michael, 27 Dec: Erin's take meds was on the last call, but not in the column. The evening
    routine ends an hour before quiet hours (20:30), and the wall's night begins later."""
    meds = step(wall, "Erin", "Evening", "take meds")
    step(wall, "Erin", "Evening", "Lay out clothes")
    await rests(wall)
    now = clock.now().astimezone(WallView(wall.app.services).now().tzinfo)
    clock.advance(now.replace(hour=20, minute=45) - now)
    view = WallView(wall.app.services)
    assert not view.is_night() and view.last_call() == ()
    hers = col(wall, await screen(wall), "Erin")
    assert "Evening, the short version" in hers and "take meds" in hers
    assert "still open" not in hers and "Lay out clothes" not in hers
    item = routines(wall).item(meds)
    assert item is not None
    routines(wall).tick(item, wall.today())
    assert "short version" not in col(wall, await screen(wall), "Erin")


async def test_the_night_calls_for_a_step_handed_on(
    wall: Scenario, evening: dict[str, int]
) -> None:
    await rests(wall)
    clock.advance(timedelta(hours=3, minutes=30))
    called = {(c.member.name, c.item.title) for c in WallView(wall.app.services).last_call()}
    assert called == {
        ("Husband", "Cover the birdcage"),
        ("Husband", "Make the lunches"),
        ("Erin", "Brush teeth"),  # F110: hers, the short version, as on her column
        ("Erin", "Water by the bed"),
    }


async def test_the_evening_check_has_it_and_a_tap_there_ticks(
    wall: Scenario, evening: dict[str, int]
) -> None:
    await rests(wall)
    await wall.advance()
    before = len(wall.inbox("Husband"))
    for _ in range(16):
        await wall.advance(minutes=30)
        await wall.run_periodic("routines.check")
    (check,) = [t for t in wall.inbox("Husband")[before:] if "birdcage" in t]
    assert "- Make the lunches" in check
    await wall.tap("Husband", "✓ Make the lunches")
    assert "Make the lunches" not in wall.edits("Husband")[-1]["text"].split("\n\n")[-1]


async def test_too_much_puts_it_back_quietly(wall: Scenario, evening: dict[str, int]) -> None:
    await rests(wall)
    await wall.advance()
    await wall.tap("Husband", "That's too much")
    assert STEPS_BACK_TEXT in wall.edits("Husband")[-1]["text"]
    page = await screen(wall)
    assert "lunches" not in col(wall, page, "Husband") and "lunches" in col(wall, page, "Erin")


async def test_with_nobody_to_have_it_it_stays(wall: Scenario, evening: dict[str, int]) -> None:
    await rests(wall, "Husband")
    await rests(wall)
    page = await screen(wall)
    assert "lunches" in col(wall, page, "Erin") and "lunches" not in col(wall, page, "Husband")


async def test_with_no_such_routine_its_a_chore_for_the_day(
    wall: Scenario, evening: dict[str, int]
) -> None:
    husband = wall.member("Husband")
    for routine in routines(wall).of(husband):
        if routine.name != "Morning":
            routines(wall).remove(routine)
    await rests(wall)
    board = wall.app.services.get(keys.taskboard)

    def his() -> list[int]:
        return [t.id for t in board.open_for(husband) if t.title == "Make the lunches"]

    (first,) = his()
    for _ in range(24):
        await wall.advance(hours=1)
        await wall.run_periodic("burnout.hand_over")
    (second,) = his()  # one a day, never two
    assert first != second and board.get(first).status == "cancelled"
    await burnout(wall).end(wall.member("Erin"))
    assert not his()


async def test_a_chore_says_its_short_version_to_whoever_has_it(wall: Scenario) -> None:
    await task(wall, "Erin", "Laundry", due=wall.today(), chore=True, both="either")
    await rests(wall)
    assert "one load, unfolded" in words(await screen(wall))
    laundry = next(
        t
        for t in wall.app.services.get(keys.taskboard).open_for(wall.member("Husband"))
        if t.title == "Laundry"
    )
    assert burnout(wall).short_for(laundry) == "one load, unfolded"
    await burnout(wall).end(wall.member("Erin"))
    assert "unfolded" not in words(await screen(wall))


async def test_said_in_chat_it_ticks_for_the_one_who_has_it(
    wall: Scenario, evening: dict[str, int]
) -> None:
    await rests(wall)
    husband = wall.member("Husband")
    assert "Make the lunches" in routines(wall).describe(husband)
    item = routines(wall).find_item(husband, "make the lunches")
    assert item is not None and item.id == evening["Make the lunches"]
    await burnout(wall).end(wall.member("Erin"))
    assert routines(wall).find_item(husband, "make the lunches") is None
