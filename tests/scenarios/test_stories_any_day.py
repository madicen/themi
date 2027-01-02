"""SY6: a Stories button on the wall on any day, and a child asking for one at the wall's mic."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime, time

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import connector_options, family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.new_year import PACIFIC
from tests.scenarios.harness import Scenario
from tests.scenarios.test_gram_tasks import web_recipe
from tests.scenarios.test_school import ready_at_the_wall, say_at_the_wall
from tests.scenarios.test_stories import ask, page, stories
from themi import clock
from themi_home import keys
from themi_home.stories import _between
from themi_home.story_asked import asks
from themi_home.story_book import BUILT_IN
from themi_home.trips import Trips
from themi_home.wall import WallModule
from themi_home.wall_view import WallView

BUTTON = 'hx-get="/wall/view/stories"'
PART = "/wall/part/top"


@pytest.fixture
async def wall(family: SeededFamily, fake_telegram: FakeTelegram) -> AsyncIterator[Scenario]:
    s = Scenario(
        family, fake_telegram, modules=[*family_modules(connector_options()), WallModule()]
    )
    await s.start()
    clock.freeze(datetime(2028, 3, 21, 15, 30, tzinfo=PACIFIC))
    yield s
    await s.stop()


def change(s: Scenario, **values: object) -> None:
    for name, value in values.items():
        s.app.store.set_household_value("stories", name, value)


async def button(s: Scenario) -> bool:
    return BUTTON in await page(s, PART)


async def test_its_off_to_start_and_opens_the_choosing(wall: Scenario) -> None:
    assert not await button(wall)
    change(wall, any_day=True)
    assert await button(wall)
    assert BUTTON in await page(wall, "/wall")
    assert "Which story?" in await page(wall, "/wall/view/stories")
    for story in BUILT_IN:
        stories(wall).put(wall.member("Erin"), story.key, on_wall=False)
    assert not await button(wall)


async def test_the_family_chooses_the_buttons_at_the_top(wall: Scenario) -> None:
    top = await page(wall, PART)
    assert "/wall/talk" in top and "/wall/focus" in top and "icons-only" not in top
    for name, value in (("talk_button", False), ("focus_button", False), ("top_buttons", "icons")):
        wall.app.store.set_household_value("wall", name, value)
    top = await page(wall, PART)
    assert "/wall/talk" not in top and "/wall/focus" not in top
    assert "icons-only" in top and 'aria-label="Settings"' in top


@pytest.mark.parametrize(
    ("at", "there"), [("06:59", False), ("07:00", True), ("18:59", True), ("19:00", False)]
)
async def test_between_its_times(
    wall: Scenario, at: str, there: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    change(wall, any_day=True)
    monkeypatch.setattr(WallView, "is_night", lambda self: False)  # a family up early
    said = time.fromisoformat(at)
    clock.freeze(datetime(2028, 3, 21, said.hour, said.minute, tzinfo=PACIFIC))
    assert stories(wall).out() == there


@pytest.mark.parametrize(
    ("at", "start", "end", "there"),
    [
        ("23:30", "20:00", "01:00", True),
        ("00:59", "20:00", "01:00", True),
        ("01:00", "20:00", "01:00", False),
        ("19:59", "20:00", "01:00", False),
        ("03:00", "07:00", "07:00", True),
    ],
)
def test_until_past_midnight(at: str, start: str, end: str, there: bool) -> None:
    times = [time.fromisoformat(t) for t in (at, start, end)]
    assert _between(*times) == there


async def test_never_at_night(wall: Scenario) -> None:
    change(wall, any_day=True, any_day_until="23:59")
    clock.freeze(datetime(2028, 3, 21, 23, 30, tzinfo=PACIFIC))
    assert not await button(wall)


async def test_not_while_everyones_away(wall: Scenario, monkeypatch: pytest.MonkeyPatch) -> None:
    change(wall, any_day=True)
    monkeypatch.setattr(Trips, "house_empty", lambda self, now=None: True)
    assert not await button(wall)


async def test_not_during_body_double(wall: Scenario) -> None:
    change(wall, any_day=True)
    erin, double = wall.member("Erin"), wall.app.services.get(keys.body_double)
    wall.primary.queue_structured({"category": "computer"})
    await double.start(erin, label="the desk")
    assert double.current(erin) is not None
    assert not await button(wall)


async def test_not_while_someones_cooking(wall: Scenario) -> None:
    change(wall, any_day=True)
    recipe = web_recipe(wall, "Pancakes", ["2 eggs"])
    wall.app.db.execute(
        "INSERT INTO cooking_sessions (member_id, recipe_id, phase, started_at, last_tap_at) "
        "VALUES (?, ?, 'cook', ?, ?)",
        (wall.member("Erin").id, recipe, clock.now().isoformat(), clock.now().isoformat()),
    )
    assert wall.app.services.get(keys.cooking).current(wall.member("Erin")) is not None
    assert not await button(wall)


# ----- asked for at the mic -----------------------------------------------------------------


@pytest.mark.parametrize(
    "said",
    [
        "Read me a story", "Themi, can you read us a story please?", "Tell me a story!",
        "I want a story", "I\u2019d like to hear another story", "Can we have a story now?",
        "a story", "Story time!", "Read me a story about a fox",
    ],
)  # fmt: skip
def test_asking_for_one(said: str) -> None:
    assert asks(said)


@pytest.mark.parametrize(
    "said",
    [
        "Tell me the story of the vacuum", "What's the story with dinner?", "I wrote a story",
        "I have to read a story for school", "remind me to read a story at 7",
        "Add a story book to my list", "Read my list", "What needs doing?",
    ],
)  # fmt: skip
def test_not_asking_for_one(said: str) -> None:
    assert not asks(said)


async def test_read_me_a_story_opens_the_choosing(wall: Scenario) -> None:
    """A child asks; the stories come up; nothing's read, and no model was asked."""
    allie, _ = await ready_at_the_wall(wall)
    opens = 'hx-get="/wall/view/stories?asked=1"'
    sheet = await say_at_the_wall(wall, allie, "Read me a story")
    assert opens not in sheet and "no stories on the wall just now" in sheet
    change(wall, any_day=True)
    before = len(wall.primary.requests)
    sheet = await say_at_the_wall(wall, allie, "Read me a story")
    assert opens in sheet and "Which one?" in sheet
    assert len(wall.primary.requests) == before
    # said once: what she says next opens nothing
    assert opens not in await say_at_the_wall(wall, allie, "What needs doing?")
    assert opens not in await page(wall, f"/wall/talk/lines?member={allie.id}")
    # with one story there, it's still hers to tap
    for story in BUILT_IN[1:]:
        stories(wall).put(wall.member("Erin"), story.key, on_wall=False)
    assert "Which story?" in await page(wall, "/wall/view/stories?asked=1")


async def test_a_grown_up_hears_what_there_is(wall: Scenario) -> None:
    stories(wall).put(wall.member("Erin"), "bear", on_wall=False)
    said = await ask(wall, action="put_on_wall")
    assert said.startswith("On the wall: ") and "Not on it: " in said
