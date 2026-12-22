"""BO4: the wall while someone's in burnout mode. Their column is short and says "The rest is
kept."; nothing on the page says why. Wednesday 21 October 2026, Los Angeles."""

from __future__ import annotations

import re
from datetime import timedelta

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import web_client
from tests.integration.test_session_page_browser import CHROME, page_in_chrome
from tests.integration.test_wall_landscape_browser import box, drawn
from tests.integration.test_wall_list_views import csrf
from tests.integration.test_wall_screen import (
    EVENING,
    column,
    frame,
    screen,
    step,
    task,
    wall,
    with_wall,
    words,
)
from tests.scenarios.harness import Scenario
from themi import clock
from themi.core import keys
from themi.standard import burnout_offers
from themi_home.wall_view import REST_KEPT, WallSettings, WallView

# BO10: the card at the top of their column, while it only asks (HTML-escaped, as the page has it)
UP_FOR = f"{burnout_offers.TITLE} Only if you&#39;d like {burnout_offers.SHOW}"

__all__ = ["wall"]  # the fixture


def col(s: Scenario, page: str, name: str) -> str:
    return words(column(page, f"m{s.member(name).id}"))


async def busy(s: Scenario) -> int:
    day = s.today()
    lunch = step(s, "Erin", "Evening", "Pack the lunches")
    step(s, "Husband", "Evening", "Cover the birdcage")
    await task(s, "Erin", "Clean the bathroom", due=day - timedelta(days=3), chore=True)
    await task(s, "Erin", "Process the mail")
    await task(s, "Husband", "Vacuum upstairs", due=day, chore=True)
    await task(s, "Erin", "Dust the shelves", due=day - timedelta(days=2), chore=True,
               both="either")  # fmt: skip
    await task(s, "Erin", "Water the plants", due=day, chore=True, both="either")
    return lunch


async def rests(s: Scenario, name: str = "Erin") -> None:
    await s.app.services.get(keys.burnout).start(s.member(name))


async def test_the_column_before_and_during_and_after(wall: Scenario) -> None:
    await busy(wall)
    clock.advance(EVENING)
    before = await screen(wall)
    hers = col(wall, before, "Erin")
    assert "Clean the bathroom" in hers and "Pack the lunches" in hers and REST_KEPT not in before
    await rests(wall)
    page = await screen(wall)
    assert re.fullmatch(
        rf"E Erin This evening (?:{re.escape(UP_FOR)} )?(?:Chores )?(?:To-do )?"
        rf"{re.escape(REST_KEPT)} View full day",
        col(wall, page, "Erin"),
    )
    assert "Cover the birdcage" in col(wall, page, "Husband")
    assert REST_KEPT not in col(wall, page, "Husband")
    for word in ("burnout", "burnt out", "rest mode", "resting", "quiet day", "empty,"):
        assert word not in words(page).lower()
    await wall.app.services.get(keys.burnout).end(wall.member("Erin"))
    assert col(wall, await screen(wall), "Erin") == hers


async def test_together_keeps_todays_and_what_cant_slip(wall: Scenario) -> None:
    await busy(wall)
    day = wall.today()
    await task(wall, "Erin", "Pay the daycare", due=day - timedelta(days=1), both="shared")
    await task(wall, "Erin", "Paint the fence", both="shared")
    await rests(wall)
    together = words(column(await screen(wall), "together"))
    assert "Water the plants" in together and "Pay the daycare" in together
    assert "Dust the shelves" not in together and "Paint the fence" not in together
    assert REST_KEPT in together


async def test_what_nobody_has_stays_and_so_does_a_medicine(wall: Scenario) -> None:
    await rests(wall, "Husband")
    await task(wall, "Erin", "Renew the car registration", due=wall.today())
    await task(wall, "Erin", "Take my thyroid pill", due=wall.today(), chore=True)
    await task(wall, "Erin", "Process the mail")
    await rests(wall)
    hers = col(wall, await screen(wall), "Erin")
    assert "Renew the car registration" in hers and "thyroid" in hers and "mail" not in hers
    assert hers.index("registration") < hers.index(REST_KEPT)


async def test_the_note_never_names_a_held_one(wall: Scenario) -> None:
    await busy(wall)
    view = WallView(wall.app.services)
    note = view.note()
    assert note is not None and "Dust the shelves" in note.text
    await rests(wall)
    assert WallView(wall.app.services).note() is None  # neither the shared one nor hers


async def test_the_night_and_the_last_chance_leave_them_out(wall: Scenario) -> None:
    lunch = await busy(wall)
    wall.app.store.save_household(wall.member("Erin"), WallSettings, last_chance_until="3 am")
    clock.advance(EVENING + timedelta(hours=3, minutes=30))  # 11:12 pm
    view = WallView(wall.app.services)
    assert {c.member.name for c in view.last_call()} == {"Erin", "Husband"}
    await rests(wall)
    assert {c.member.name for c in view.last_call()} == {"Husband"}
    night = view.night()
    assert night is not None and [m.name for m, _ in night.by_person()] == ["Husband"]
    clock.advance(timedelta(hours=2))  # after midnight: the last chance
    page = await screen(wall)
    assert "Last chance" not in col(wall, page, "Erin")
    assert "Last chance" in col(wall, page, "Husband")
    await rests(wall, "Husband")
    # F110: with nobody to hand the lunches to they're in her short version (BO6b), so they
    # show; once done, nobody has a step left and "Last call" goes
    assert [c.item.title for c in view.last_call()] == ["Pack the lunches"]
    routines = wall.app.services.get(keys.routines)
    lunches = routines.item(lunch)
    assert lunches is not None
    routines.tick(lunches, wall.today() - timedelta(days=1))
    clock.advance(timedelta(minutes=11))
    assert view.last_call() == ()
    assert "Last call" not in await screen(wall)


async def test_the_night_shows_their_short_version(wall: Scenario) -> None:
    """F110 (Michael, 21 Dec): her evening meds were on the wall but not in the night's last
    call. The night shows what the evening does: the short version, so a medicine step."""
    await busy(wall)
    step(wall, "Erin", "Evening", "Take my evening pills")
    wall.app.store.save_household(wall.member("Erin"), WallSettings, last_chance_until="3 am")
    await task(wall, "Erin", "Fold the towels", due=wall.today(), chore=True)
    await rests(wall)
    clock.advance(EVENING + timedelta(hours=3, minutes=30))  # 11:12 pm
    view = WallView(wall.app.services)
    hers = [c.item.title for c in view.last_call() if c.member.name == "Erin"]
    assert hers == ["Take my evening pills"]  # not the lunches
    assert "Take my evening pills" in words(await screen(wall))
    clock.advance(timedelta(hours=2))  # after midnight: the last chance
    strip = col(wall, await screen(wall), "Erin")
    assert "Last chance" in strip and "evening pills" in strip
    assert "lunches" not in strip and "Fold the towels" not in strip


async def test_the_full_day_is_as_it_was_and_ticks(wall: Scenario) -> None:
    await busy(wall)
    mail = await task(wall, "Erin", "Ring the plumber")
    await rests(wall)
    async with web_client(wall) as client:
        await frame(wall, client)
        view = await client.get(f"/wall/view/person/{wall.member('Erin').id}")
        assert "Ring the plumber" in view.text and "Clean the bathroom" in view.text
        assert REST_KEPT not in view.text
        who = f"person/{wall.member('Erin').id}"
        await client.post(
            "/wall/tap",
            data={"key": f"task-{mail.id}", "view": who},
            headers={"X-CSRF-Token": await csrf(client)},
        )
    assert wall.app.services.get(keys.taskboard).get(mail.id).status == "done"


async def test_the_phones_people_page_is_as_short(wall: Scenario) -> None:
    await busy(wall)
    who = f"/wall/view/person/{wall.member('Erin').id}"
    async with web_client(wall) as client:
        await frame(wall, client)
        assert f'data-opens="{who}"' in (await client.get("/wall?tab=people")).text
        await rests(wall)
        assert f'data-opens="{who}?short=1"' in (await client.get("/wall?tab=people")).text
        page = words((await client.get(f"{who}?short=1")).text)
        assert REST_KEPT in page and "View full day" in page
        assert "Clean the bathroom" not in page and "Pack the lunches" not in page
        await wall.app.services.get(keys.burnout).end(wall.member("Erin"))
        again = words((await client.get(f"{who}?short=1")).text)
        assert REST_KEPT not in again and "Clean the bathroom" in again


async def test_a_task_dropped_on_the_column_is_kept(wall: Scenario) -> None:
    theirs = await task(wall, "Husband", "Fix the gate")
    await rests(wall)
    await wall.app.services.get(keys.taskboard).reassign(theirs.id, wall.member("Erin"))
    hers = col(wall, await screen(wall), "Erin")
    assert "Fix the gate" not in hers and REST_KEPT in hers


async def test_the_wall_without_the_module(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    scenario = with_wall(family, fake_telegram)
    await scenario.start()
    try:
        await busy(scenario)
        view = WallView(scenario.app.services)
        scenario.app.services.provide(keys.burnout, None)
        assert view.resting() == set()
        assert all(not c.rest for c in view.columns())
    finally:
        await scenario.stop()


@pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")
@pytest.mark.parametrize(("width", "height"), [(1080, 1920), (1920, 1080)])
async def test_the_line_is_seen_upright_and_across(wall: Scenario, width: int, height: int) -> None:
    await busy(wall)
    await rests(wall)
    page = await screen(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=width, height=height) as tab:
        await drawn(tab, page)
        here = f"#col-m{wall.member('Erin').id}"
        line = await box(tab, f"{here} .wall-rest")
        assert line["width"] > 0 and line["height"] > 0
        assert line["right"] <= width
        # BO9: it fills what's left of the body, lined up with the items' edges
        body, foot = (
            await box(tab, f"{here} .wall-col-body"),
            await box(tab, f"{here} .wall-col-foot"),
        )
        assert line["left"] == pytest.approx(foot["left"], abs=1)
        assert line["right"] == pytest.approx(foot["right"], abs=1)
        assert line["bottom"] <= foot["top"] and line["bottom"] >= body["bottom"] - 24
        assert line["height"] >= (body["bottom"] - body["top"]) / 2
        words = await box(tab, f"{here} .wall-rest-words")
        middle = (line["left"] + line["right"]) / 2
        assert (words["left"] + words["right"]) / 2 == pytest.approx(middle, abs=2)


@pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")
async def test_under_a_full_column_it_is_a_short_box(wall: Scenario) -> None:
    """BO9: Together with things on it: the box is short, and doesn't push the foot down."""
    await busy(wall)
    day = wall.today()
    for n in range(14):
        await task(wall, "Erin", f"Shared thing {n}", due=day, chore=True, both="either")
    await rests(wall)
    page = await screen(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await drawn(tab, page)
        line = await box(tab, "#col-together .wall-rest")
        foot = await box(tab, "#col-together .wall-col-foot")
        body = await box(tab, "#col-together .wall-col-body")
        assert 60 <= line["height"] <= 200
        assert line["left"] == pytest.approx(foot["left"], abs=1)
        assert body["bottom"] <= foot["top"]  # the body scrolls; the foot stays put


@pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")
async def test_the_line_is_seen_on_a_phone(wall: Scenario) -> None:
    await busy(wall)
    await rests(wall)
    async with web_client(wall) as client:
        await frame(wall, client)
        page = (await client.get("/wall?tab=people")).text
        sheet = (await client.get(f"/wall/view/person/{wall.member('Erin').id}?short=1")).text
    clock.resume()
    page = re.sub(r'(<div id="wall-view")[^>]*>', lambda m: f"{m[1]}>{sheet}", page)
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=390, height=844) as tab:
        await drawn(tab, page)
        line = await box(tab, "#wall-view .wall-rest")
        assert line["height"] > 0 and line["right"] <= 390
        assert await tab.value("!!document.querySelector('#wall-view .wall-rest svg')")  # BO9


async def test_with_four_people_the_strip_says_it(wall: Scenario) -> None:
    for name in ("Ada", "Bo"):
        wall.app.store.create_member(wall.member("Erin"), name)
    await busy(wall)
    await rests(wall)
    page = await screen(wall)
    strip = words(page[page.index("wall-strip") : page.index("strip-go")])
    assert "Water the plants" in strip and "Dust the shelves" not in strip
    assert REST_KEPT in col(wall, page, "Erin")


async def test_the_column_comes_back_a_little_at_a_time(wall: Scenario) -> None:
    """BO7: what's been brought up is there, and the rest still says it's kept."""
    await busy(wall)
    await rests(wall)
    clock.advance(timedelta(days=2))
    await wall.app.services.get(keys.burnout).end(wall.member("Erin"))
    hers = col(wall, await screen(wall), "Erin")
    assert REST_KEPT in hers and "Process the mail" not in hers
    clock.advance(timedelta(days=1, hours=2))
    await wall.run_periodic("burnout.ease")
    hers = col(wall, await screen(wall), "Erin")
    assert REST_KEPT in hers
    assert ("Process the mail" in hers) != ("Clean the bathroom" in hers)  # the day's one
    clock.advance(timedelta(days=15))
    await wall.run_periodic("burnout.ease")
    hers = col(wall, await screen(wall), "Erin")
    assert "Process the mail" in hers and "Clean the bathroom" in hers and REST_KEPT not in hers
