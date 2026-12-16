"""WL2: the wall at 7:42 pm, as on the Themi Wall Plan's mock-up.

Erin's husband has an evening routine and two chores (one from yesterday); Erin has a chore
and no evening routine; the bins are either of theirs, from yesterday; the family list has
two to-dos. One look at the frame shows all of it, each in its place.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import timedelta

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import web_client
from tests.integration.test_wall_screen import (
    EVENING,
    column,
    frame,
    screen,
    step,
    task,
    with_wall,
    words,
)
from tests.integration.test_wall_taps import tap
from tests.scenarios.harness import Scenario
from themi import clock
from themi.core import keys


@pytest.fixture
async def wall(family: SeededFamily, fake_telegram: FakeTelegram) -> AsyncIterator[Scenario]:
    scenario = with_wall(family, fake_telegram)
    await scenario.start()
    try:
        yield scenario
    finally:
        await scenario.stop()


async def test_michael_and_erins_evening_on_one_screen(wall: Scenario) -> None:
    day = wall.today()
    yesterday = day - timedelta(days=1)
    for title in ("Cycle the dishwasher", "Take meds", "Cover the birdcage"):
        step(wall, "Husband", "Evening", title)
    step(wall, "Erin", "Morning", "Walk dog")
    await task(wall, "Husband", "Refill pet feeders", due=day, chore=True)
    await task(wall, "Husband", "Declutter the kitchen", due=yesterday, chore=True)
    await task(wall, "Husband", "Vacuum upstairs")
    await task(wall, "Erin", "Clean the upstairs bathroom", due=day, chore=True)
    await task(wall, "Erin", "Process the mail")
    await task(wall, "Erin", "Bring bins in", due=yesterday, chore=True, both="either")
    await task(wall, "Erin", "Move Mimi's box upstairs", both="shared")
    await task(wall, "Husband", "Unjam the vacuum", both="shared")
    clock.advance(EVENING)

    page = await screen(wall)

    husband = words(column(page, f"m{wall.member('Husband').id}"))
    assert husband == (
        "H Husband This evening Evening routine 🍽️ Cycle the dishwasher 💊 Take meds "
        "🦜 Cover the birdcage Chores 🧹 Declutter the kitchen from yesterday "
        "🥣 Refill pet feeders To-do 🧹 Vacuum upstairs View full day"  # WL9c: each column's foot
    )
    erin = words(column(page, f"m{wall.member('Erin').id}"))
    assert erin == (
        "E Erin This evening Evening routine Nothing set for this evening "
        "Chores 🚽 Clean the upstairs bathroom To-do ✉️ Process the mail View full day"
    )
    together = words(column(page, "together"))
    assert together == (
        "Together This evening Either of you 🗑️ Bring bins in from yesterday "
        "Family to-do Move Mimi&#39;s box upstairs 🧹 Unjam the vacuum View shared list"
    )
    assert "Bring bins in is still waiting from yesterday." in page
    assert "Walk dog" not in page  # a morning step, not shown in the evening

    # WL9c: Erin ticks her chore. It stays, struck through, so a wrong tap can be undone
    # there; ten minutes on it has folded into "✓ 1 done".
    bathroom = next(
        t
        for t in wall.app.services.get(keys.taskboard).open_for(wall.member("Erin"))
        if t.title == "Clean the upstairs bathroom"
    )
    async with web_client(wall) as client:
        await frame(wall, client)
        await tap(wall, client, f"task-{bathroom.id}")
    erin = words(column(await screen(wall), f"m{wall.member('Erin').id}"))
    assert erin.startswith("E Erin 1 done tonight") and "Clean the upstairs bathroom" in erin
    clock.advance(timedelta(minutes=11))
    erin = words(column(await screen(wall), f"m{wall.member('Erin').id}"))
    assert "Clean the upstairs bathroom" not in erin and "Chores ✓ 1 done" in erin

    # WL9d: her column's "View full day" opens her whole day, and Together's its page.
    erin_id = wall.member("Erin").id
    assert f'hx-get="/wall/view/person/{erin_id}"' in column(await screen(wall), f"m{erin_id}")
    async with web_client(wall) as client:
        await frame(wall, client)
        mine = words((await client.get(f"/wall/view/person/{erin_id}")).text)
        ours = words((await client.get("/wall/view/together")).text)
    assert "Erin's day 1 done tonight 1 to-do on your list" in mine
    assert "To-do 1 open Work through these at your own pace. ✉️ Process the mail" in mine
    assert "Chores 🚽 Clean the upstairs bathroom" in mine  # ticked, still there for the day
    assert "Things either of you could pick up. This evening 3 open · 0 done" in ours
    assert "Family to-do 2 open Move Mimi&#39;s box upstairs 🧹 Unjam the vacuum" in ours
    assert "Either of you 🗑️ Bring bins in from yesterday" in ours


async def test_erin_ticks_her_meds_from_her_phone(wall: Scenario) -> None:
    """WL12: on her phone Erin opens People, picks herself, ticks Take meds on her page, and
    the frame's column shows it done."""
    from tests.fixtures.web import sign_in

    meds = step(wall, "Erin", "Evening", "Take meds")
    clock.advance(EVENING)
    erin = wall.member("Erin")
    async with web_client(wall) as phone:
        await sign_in(wall, phone, "Erin")
        people = (await phone.get(f"/wall?tab=people&who={erin.id}")).text
        assert f'hx-get="/wall/view/person/{erin.id}" hx-trigger="load"' in people
        page = (await phone.get(f"/wall/view/person/{erin.id}")).text
        key = f"step-{meds}-{wall.today().isoformat()}"
        assert f'data-key="{key}"' in page and "Take meds" in page
        await tap(wall, phone, key, view="person", member=str(erin.id))
    column_ = words(column(await screen(wall), f"m{erin.id}"))
    assert column_.startswith("E Erin 1 done tonight")
