"""KL1-KL8: the Little stage, one to five. She joins the family's work; nothing counts it."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from datetime import datetime, time
from html import unescape
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.cookbook import load, recipe
from tests.fixtures.family import SeededFamily, adults
from tests.fixtures.web import flash, sign_in, site, web_client
from tests.integration.test_wall_screen import frame, with_wall, words
from tests.scenarios.harness import Scenario
from tests.scenarios.test_baby import BORN, linked, log_args, result
from tests.scenarios.test_baby_wall import get_part
from tests.scenarios.test_triage import ERIN
from tests.unit.test_cook_screen import lines
from tests.unit.test_pdf import a_jpeg
from themi import clock
from themi.accounts import SYSTEM, Child, PermissionDenied, Role
from themi.energy.model import EnergyModel, band_for
from themi.standard.routines import Item
from themi.standard.tasks import Task
from themi_home import keys
from themi_home.baby import BabySettings
from themi_home.little import PAGES, SEED, HelpLibrary, LittleSettings, months_from_words
from themi_home.little_daycare import Daycare

PACIFIC = ZoneInfo("America/Los_Angeles")
__all__ = ["linked", "site"]


@pytest.fixture
def at_two() -> None:
    """Allie at two (born 14 Aug 2026), a Tuesday afternoon."""
    clock.freeze(datetime(2028, 9, 5, 15, 30, tzinfo=PACIFIC))


def allie_little(scenario: Scenario, *, from_baby: bool = True) -> Child:
    erin = scenario.member("Erin")
    allie = scenario.app.store.create_child(
        erin, "Alex", BORN, nickname="Allie", pronouns="she", guardians=adults(scenario.app.store)
    )
    children = scenario.app.services.get(keys.children)
    if from_baby:
        children.turn_on(erin, allie.id, "baby")
    children.turn_on(erin, allie.id, "little")
    return allie


def library(scenario: Scenario) -> HelpLibrary:
    found = scenario.app.services.maybe(keys.help_library)
    assert found is not None
    return found


# ----- KL1 ---------------------------------------------------------------------------------


async def test_little_moves_her_settings_and_the_baby_module_stops(
    scenario: Scenario, at_two: None
) -> None:
    erin = scenario.member("Erin")
    store = scenario.app.store
    allie = store.create_child(
        erin, "Alex", BORN, nickname="Allie", pronouns="she", guardians=adults(store)
    )
    children = scenario.app.services.get(keys.children)
    children.turn_on(erin, allie.id, "baby")
    store.save_household(
        erin, BabySettings, contacts=("Pediatrician (555) 010-1000",), allergies="Peanuts"
    )
    logs = scenario.app.services.get(keys.baby_logs)
    assert [b.id for b in logs.babies()] == [allie.id]
    children.turn_on(erin, allie.id, "little")
    little = store.household(LittleSettings)
    assert little.contacts == ("Pediatrician (555) 010-1000",)
    assert little.allergies == "Peanuts"
    assert logs.babies() == []  # the Baby stage no longer acts for her
    assert children.in_stage(allie.id, "little")


async def test_a_guardian_turns_little_on_never_a_birthday(
    scenario: Scenario, at_two: None
) -> None:
    erin = scenario.member("Erin")
    allie = scenario.app.store.create_child(
        erin, "Alex", BORN, nickname="Allie", pronouns="she", guardians=adults(scenario.app.store)
    )
    children = scenario.app.services.get(keys.children)
    offered = children.offered(allie, clock.now().date())
    assert offered is not None and offered.id == "little"
    assert children.stage(allie.id) is None


async def test_the_help_library_is_seeded_and_matches_by_title_and_age(
    scenario: Scenario, at_two: None
) -> None:
    help_library = library(scenario)
    entries = help_library.entries()
    assert len(entries) == len(SEED) >= 40
    at_two_lines = [e.line for e in help_library.for_chore("Fold the laundry", 24)]
    assert "She could match the socks." in at_two_lines
    assert "She could fold the washcloths and small towels." not in at_two_lines
    at_four = [e.line for e in help_library.for_chore("Fold the laundry", 48)]
    assert "She could fold the washcloths and small towels." in at_four
    assert help_library.for_chore("Pay the water bill", 24) == []  # "water" isn't "plants"…
    assert [e.line for e in help_library.for_chore("Water the plants", 24)] == [
        "She could water them with a small cup."
    ]


async def test_parents_edit_the_library_and_put_back_the_start(
    scenario: Scenario, at_two: None
) -> None:
    allie_little(scenario)
    help_library = library(scenario)
    erin = scenario.member("Erin")
    added = help_library.add(erin, "compost", 24, 60, "She could carry the peelings out.")
    assert [e.line for e in help_library.for_chore("Empty the compost", 30)] == [added.line]
    help_library.change(erin, added.id, "compost", 24, 60, "She could tip the peelings in.")
    assert help_library.for_chore("compost", 30)[0].line == "She could tip the peelings in."
    help_library.remove(erin, added.id)
    assert help_library.for_chore("compost", 30) == []
    first = help_library.entries()[0]
    help_library.remove(erin, first.id)
    help_library.put_back(erin)
    assert len(help_library.entries()) == len(SEED)
    assert months_from_words("2½") == 30 and months_from_words("30 months") == 30


async def test_only_a_parent_edits_the_library(scenario: Scenario, at_two: None) -> None:
    allie_little(scenario)
    grandma = scenario.app.store.create_member(scenario.member("Erin"), "Grandma", Role.MEMBER)
    with pytest.raises(PermissionDenied):
        library(scenario).add(grandma, "x", 12, 24, "y")


async def test_the_library_page_and_the_not_offered_note(scenario: Scenario, at_two: None) -> None:
    allie_little(scenario)
    async with web_client(scenario) as client:
        csrf = await sign_in(scenario, client, "Erin")
        page = await client.get("/children/help")
        assert page.status_code == 200 and "She could match the socks." in page.text
        response = await client.post(
            "/children/help",
            data={"csrf": csrf, "action": "add", "pattern": "compost", "from": "2",
                  "to": "5", "line": "She could carry the peelings out."},
        )  # fmt: skip
        assert response.status_code == 303
        assert "Added." in await flash(client, "/children/help")
        assert library(scenario).for_chore("compost", 30)
        module = await client.get("/modules/children_little")
        text = module.text.casefold()
        assert "not offered" in text and "stickers" in text
        for word in ("reward points", "streak counter", "earn stars"):
            assert word not in text


# ----- KL2 ---------------------------------------------------------------------------------


async def chore(scenario: Scenario, title: str, who: str = "Erin", at: time | None = None) -> Task:
    board = scenario.app.services.get(keys.taskboard)
    member = scenario.member(who)
    return await board.create(
        member, title, "physical", 2, scenario.today(), nudge=False, assignee=member, due_time=at
    )


async def cues_now(scenario: Scenario) -> list[str]:
    before = {n: len(scenario.inbox(n)) for n in ("Erin", "Husband")}
    await scenario.run_periodic("little.cues")
    await scenario.advance(hours=1)  # low priority: it goes at a good moment
    return [t for n in ("Erin", "Husband") for t in scenario.inbox(n)[before[n] :]]


async def test_a_cue_comes_before_the_chore_to_its_parent(scenario: Scenario, at_two: None) -> None:
    allie_little(scenario)
    await chore(scenario, "Fold the laundry", at=time(16))
    clock.freeze(datetime(2028, 9, 5, 14, 30, tzinfo=PACIFIC))
    assert await cues_now(scenario) == []  # too early: it comes in the hour before
    clock.freeze(datetime(2028, 9, 5, 15, 15, tzinfo=PACIFIC))
    sent = await cues_now(scenario)
    assert sent == ["Fold the laundry at 4. She could match the socks."]
    assert scenario.inbox("Husband") == []
    assert scenario.last_buttons("Erin") == ["Thanks", "Not this one"]
    assert await cues_now(scenario) == []  # one a chore a day


async def test_two_a_day_at_most(scenario: Scenario, at_two: None) -> None:
    allie_little(scenario)
    for title in ("Fold the laundry", "Water the plants", "Feed the cats"):
        await chore(scenario, title)
    sent = await cues_now(scenario)
    assert len(sent) == 2
    assert await cues_now(scenario) == []


async def test_held_while_their_capacity_reads_low(scenario: Scenario, at_two: None) -> None:
    allie_little(scenario)
    await chore(scenario, "Fold the laundry")
    erin = scenario.member("Erin")
    energy = scenario.app.services.energy
    assert isinstance(energy, EnergyModel)
    energy.state(erin, "sick", True)
    assert band_for(energy.capacity(erin)) == "low"
    assert await cues_now(scenario) == []
    scenario.app.services.energy.state(erin, "sick", False)
    assert await cues_now(scenario) == ["Fold the laundry today. She could match the socks."]


async def test_no_cue_without_a_way_to_help_or_with_the_switch_off(
    scenario: Scenario, at_two: None
) -> None:
    allie_little(scenario)
    await chore(scenario, "Renew the car registration")
    assert await cues_now(scenario) == []
    await chore(scenario, "Fold the laundry")
    scenario.app.store.save_household(scenario.member("Erin"), LittleSettings, cues=False)
    assert await cues_now(scenario) == []


async def test_three_wave_offs_stop_that_chore_until_turned_back_on(
    scenario: Scenario, at_two: None
) -> None:
    allie = allie_little(scenario)
    cues = scenario.app.services.get(keys.little_cues)
    task = await chore(scenario, "Fold the laundry")
    board = scenario.app.services.get(keys.taskboard)
    replies: list[str] = []
    for day in range(3):
        clock.freeze(datetime(2028, 9, 5 + day, 10, tzinfo=PACIFIC))
        board._move_round(task, scenario.today())  # due again today
        assert await cues_now(scenario) == ["Fold the laundry today. She could match the socks."]
        replies = await scenario.tap("Erin", "Not this one")
    assert replies == [
        "Okay. No more of these for Fold the laundry. They can come back from Ways she can "
        "help on the website."
    ]
    clock.freeze(datetime(2028, 9, 8, 10, tzinfo=PACIFIC))
    board._move_round(task, scenario.today())
    assert await cues_now(scenario) == []
    assert [s.title for s in cues.stopped_list()] == ["Fold the laundry"]
    async with web_client(scenario) as client:
        csrf = await sign_in(scenario, client, "Erin")
        assert "Cues stopped" in (await client.get("/children/help")).text
        await client.post(
            "/children/help",
            data={"csrf": csrf, "action": "cue_on", "child": str(allie.id), "task": str(task.id)},
        )
    assert cues.stopped_list() == []
    assert await cues_now(scenario) == ["Fold the laundry today. She could match the socks."]


async def test_an_unanswered_cue_just_goes_away(scenario: Scenario, at_two: None) -> None:
    allie_little(scenario)
    await chore(scenario, "Fold the laundry", at=time(16))
    clock.freeze(datetime(2028, 9, 5, 15, 15, tzinfo=PACIFIC))
    assert len(await cues_now(scenario)) == 1
    assert await scenario.advance(hours=6) == []  # no follow-up, no reminder


# ----- KL3 ---------------------------------------------------------------------------------


@pytest.fixture
async def wall(family: SeededFamily, fake_telegram: FakeTelegram) -> AsyncIterator[Scenario]:
    scenario = with_wall(family, fake_telegram)
    await scenario.start()
    try:
        yield scenario
    finally:
        await scenario.stop()


def bedtime_with_her(s: Scenario) -> tuple[Child, list[Item]]:
    """Allie at two; Erin's bedtime routine (7 to 8 pm) with three steps, done with her."""
    clock.freeze(datetime(2028, 9, 5, 19, 10, tzinfo=PACIFIC))
    allie = allie_little(s)
    erin = s.member("Erin")
    routines = s.app.services.get(keys.routines)
    bedtime, _ = routines.set(erin, "Bedtime", time(19), time(20))
    steps = [routines.add_item(bedtime, t) for t in ("Bath", "Teeth", "Story")]
    s.app.services.get(keys.little_routines).mark(erin, bedtime.id, allie.id)
    return allie, steps


async def touch(s: Scenario, item_id: int) -> str:
    async with web_client(s) as client:
        await frame(s, client)
        page = await client.get("/wall")
        csrf = page.text.split('"X-CSRF-Token": "')[1].split('"')[0]
        response = await client.post("/wall/little", data={"item": str(item_id), "csrf": csrf})
        assert response.status_code == 200
        return response.text


def tiles(html: str) -> list[str]:
    """The tiles' words, '(dim)' after a dimmed one."""
    return [
        words(m.group(2)) + (" (dim)" if "dim" in m.group(1) else "")
        for m in re.finditer(r'<button[^>]*class="wall-little-tile([^"]*)"[^>]*>(.*?)</button>',
                             html, re.DOTALL)
    ]  # fmt: skip


async def test_a_routine_with_her_shows_as_tiles_while_it_is_on(wall: Scenario) -> None:
    bedtime_with_her(wall)
    html = await get_part(wall, "columns")
    assert "Allie's bedtime" in unescape(html)
    assert tiles(html) == ["Bath", "Teeth", "Story"]
    assert html.count('class="wall-little-drawing"') == 3  # no photos yet: the drawing
    clock.freeze(datetime(2028, 9, 5, 18, 30, tzinfo=PACIFIC))
    assert "wall-little" not in await get_part(wall, "columns")  # not before it starts


async def test_a_touch_dims_and_ticks_the_shared_routine(wall: Scenario) -> None:
    _, (bath, teeth, _story) = bedtime_with_her(wall)
    routines = wall.app.services.get(keys.routines)
    day = wall.today()
    html = await touch(wall, bath.id)
    assert tiles(html) == ["Bath (dim)", "Teeth", "Story"]
    assert routines.ticked(bath, day)  # Erin's own step is ticked too: one routine
    html = await touch(wall, bath.id)
    assert tiles(html) == ["Bath", "Teeth", "Story"] and not routines.ticked(bath, day)
    routines.tick(teeth, day)  # ticked by Erin in chat: dim on the wall too
    assert tiles(await get_part(wall, "columns")) == ["Bath", "Teeth (dim)", "Story"]


async def test_no_celebration_when_the_last_tile_dims(wall: Scenario) -> None:
    _, steps = bedtime_with_her(wall)
    before = len(wall.telegram.calls_in_order("sendMessage"))
    html = ""
    for step in steps:
        html = await touch(wall, step.id)
    assert "wall-little" not in html  # the card just goes
    for word in ("all done", "well done", "great job", "star", "🎉"):
        assert word not in html.casefold()
    assert len(wall.telegram.calls_in_order("sendMessage")) == before


async def test_a_photo_for_a_step_shows_on_its_tile(wall: Scenario) -> None:
    _, (bath, _, _) = bedtime_with_her(wall)
    async with web_client(wall) as client:
        csrf = await sign_in(wall, client, "Erin")
        page = await client.get("/children/routines")
        assert "Bedtime" in page.text and "Add a photo" in page.text
        response = await client.post(
            "/children/routines",
            data={"csrf": csrf, "action": "picture", "item": str(bath.id)},
            files={"photo": ("bath.jpg", a_jpeg(8, 8), "image/jpeg")},
        )
        assert response.status_code == 303
        assert "Picture added." in await flash(client, "/children/routines")
    raw = wall.app.store.db.one("SELECT data FROM little_step_pictures")
    assert raw is not None and a_jpeg(8, 8)[:20] not in bytes(raw["data"])  # encrypted
    html = await get_part(wall, "columns")
    assert f'src="/wall/little/picture/{bath.id}"' in html
    assert html.count('class="wall-little-drawing"') == 2
    async with web_client(wall) as client:
        await frame(wall, client)
        picture = await client.get(f"/wall/little/picture/{bath.id}")
        assert picture.status_code == 200 and picture.content == a_jpeg(8, 8)


async def test_only_the_routines_own_person_marks_it(wall: Scenario) -> None:
    allie, _ = bedtime_with_her(wall)
    erin_bedtime = wall.app.services.get(keys.routines).find(wall.member("Erin"), "Bedtime")
    assert erin_bedtime is not None
    with pytest.raises(PermissionError):
        wall.app.services.get(keys.little_routines).mark(
            wall.member("Husband"), erin_bedtime.id, allie.id
        )


# ----- KL4 ---------------------------------------------------------------------------------


async def a_done_together_chore(s: Scenario, title: str = "Fold the laundry") -> Task:
    task = await chore(s, title)
    s.app.db.execute("UPDATE tasks SET either = 1 WHERE id = ?", (task.id,))
    board = s.app.services.get(keys.taskboard)
    await board.complete(task.id, s.member("Erin"))
    return task


async def long_press(s: Scenario, key: str) -> str:
    async with web_client(s) as client:
        await frame(s, client)
        page = await client.get("/wall")
        csrf = page.text.split('"X-CSRF-Token": "')[1].split('"')[0]
        response = await client.post("/wall/helped", data={"key": key, "csrf": csrf})
        assert response.status_code == 200
        return response.text


def helped(html: str, key: str) -> list[str]:
    entry = re.search(rf'<li[^>]*data-helped="{key}".*?</li>', html, re.DOTALL)
    assert entry is not None, f"no done Together entry {key}"
    return re.findall(r'class="wall-avatar wall-helped"[^>]*>([^<]*)<', entry.group(0))


async def test_a_long_press_puts_her_picture_on_a_done_together_chore(wall: Scenario) -> None:
    clock.freeze(datetime(2028, 9, 5, 15, 30, tzinfo=PACIFIC))
    allie_little(wall)
    task = await a_done_together_chore(wall)
    key = f"task-{task.id}"
    assert helped(await get_part(wall, "columns"), key) == []
    assert helped(await long_press(wall, key), key) == ["A"]
    assert helped(await long_press(wall, key), key) == []  # again: off
    assert helped(await long_press(wall, key), key) == ["A"]


async def test_it_is_gone_the_next_day_and_nothing_is_kept(wall: Scenario) -> None:
    clock.freeze(datetime(2028, 9, 5, 15, 30, tzinfo=PACIFIC))
    allie_little(wall)
    task = await a_done_together_chore(wall)
    await long_press(wall, f"task-{task.id}")
    clock.freeze(datetime(2028, 9, 6, 9, 0, tzinfo=PACIFIC))
    tiles = wall.app.services.get(keys.together_tiles)
    assert tiles.helpers(task.id) == ()
    assert wall.app.db.scalar("SELECT COUNT(*) FROM little_helped") == 0


async def test_no_long_press_without_a_little_one(wall: Scenario) -> None:
    clock.freeze(datetime(2028, 9, 5, 15, 30, tzinfo=PACIFIC))
    await a_done_together_chore(wall)
    assert "data-helped" not in await get_part(wall, "columns")


# ----- KL6: daycare and sick days ----------------------------------------------------------


def daycare(scenario: Scenario) -> Daycare:
    found = scenario.app.services.maybe(keys.daycare)
    assert found is not None
    return found


def her_week(scenario: Scenario) -> Child:
    """Allie goes to daycare on Wednesdays: Erin drops her off at 8:30, Husband picks her up
    at 5."""
    allie = allie_little(scenario)
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    daycare(scenario).set_day(erin, allie.id, 2, time(8, 30), erin.id, time(17), husband.id)
    scenario.app.store.save_household(
        erin, LittleSettings, daycare_place="Little Acorns, 12 Oak St",
        daycare_bag=("spare clothes", "diapers", "water bottle"),
    )  # fmt: skip
    return allie


def cards(scenario: Scenario, status: str = "pending") -> list[tuple[str, str, dict[str, Any]]]:
    store = scenario.app.store
    return [
        (store.get_member(r["member_id"]).name, r["summary"], json.loads(r["payload"]))
        for r in scenario.app.db.query(
            "SELECT * FROM pending_actions WHERE category = 'daycare' AND status = ? ORDER BY id",
            (status,),
        )
    ]


def tuesday_evening() -> None:
    clock.freeze(datetime(2028, 9, 5, 18, 5, tzinfo=PACIFIC))


async def test_a_fever_dose_is_logged_for_her_in_little(scenario: Scenario, at_two: None) -> None:
    allie_little(scenario, from_baby=False)  # never in the Baby stage here
    args = log_args(kind="dose", medicine="Tylenol", dose="5ml", when="3:00", note="fever 101.2")
    scenario.primary.queue_tool_call("log_child", args)
    replies = await scenario.say("Erin", "gave her tylenol 5ml at 3, fever 101.2")
    assert replies[-1].startswith("Logged: Tylenol 5ml at 3:00")


async def test_the_evening_before_her_events_and_the_bag_list(
    scenario: Scenario, linked: FakeGcal, at_two: None
) -> None:
    her_week(scenario)
    await scenario.run_periodic("little.daycare")
    assert cards(scenario) == []  # not before 6 pm
    tuesday_evening()
    await scenario.run_periodic("little.daycare")
    found = cards(scenario)
    assert [(who, summary) for who, summary, _ in found] == [
        ("Erin", "Drop off Allie, Wednesday at 8:30 am, on your calendar"),
        ("Husband", "Pick up Allie, Wednesday at 5 pm, on your calendar"),
    ]
    payload = found[0][2]
    assert payload["calendar"] == "mine" and payload["location"] == "Little Acorns, 12 Oak St"
    assert payload["starts"] == "2028-09-06T08:30:00-07:00"
    assert any(
        m == "Allie's daycare bag for tomorrow: spare clothes, diapers, water bottle."
        for m in scenario.inbox("Erin")
    )
    assert not any("daycare bag" in m for m in scenario.inbox("Husband"))
    await scenario.run_periodic("little.daycare")
    assert len(cards(scenario)) == 2  # once a day


async def test_a_parent_swaps_pick_up_before_the_evening(
    scenario: Scenario, linked: FakeGcal, at_two: None
) -> None:
    her_week(scenario)
    scenario.primary.queue_tool_call(
        "daycare_swap", {"child": "", "day": "tomorrow", "which": "pick_up", "to": "Erin"}
    )
    scenario.primary.queue_text("Done.")
    await scenario.say("Husband", "Can you do pick-up tomorrow?")
    assert result(scenario) == ("Allie, Wednesday: drop-off 8:30 am Erin, pick-up 5 pm Erin.")
    tuesday_evening()
    await scenario.run_periodic("little.daycare")
    assert [who for who, _, _ in cards(scenario)] == ["Erin", "Erin"]
    scenario.primary.queue_tool_call(
        "daycare_swap", {"child": "", "day": "tomorrow", "which": "pick_up", "to": "Husband"}
    )
    scenario.primary.queue_text("")
    await scenario.say("Erin", "Actually can you do pick-up tomorrow?")
    assert "on the calendar already" in result(scenario)


async def test_only_her_parents_swap(scenario: Scenario, at_two: None) -> None:
    allie = her_week(scenario)
    gran = scenario.app.store.create_member(SYSTEM, "Gran", Role.MEMBER)
    with pytest.raises(PermissionError):
        daycare(scenario).set_day(gran, allie.id, 3, time(9), None, time(15), None)


async def test_a_sick_day_takes_her_day_off_and_offers_moves(
    scenario: Scenario, linked: FakeGcal, at_two: None
) -> None:
    her_week(scenario)
    wednesday = lambda h: datetime(2028, 9, 6, h, tzinfo=PACIFIC).isoformat()  # noqa: E731
    linked.add_event(ERIN, wednesday(10), wednesday(11), summary="Dentist")
    linked.add_event(ERIN, wednesday(14), wednesday(15), summary="Planning")
    await scenario.run_periodic("calendar.busy")
    tuesday_evening()
    await scenario.run_periodic("little.daycare")
    assert len(cards(scenario)) == 2
    scenario.primary.queue_tool_call("child_sick_day", {"child": "Allie", "day": "tomorrow"})
    scenario.primary.queue_text("Got it.")
    await scenario.say("Erin", "Allie's home sick tomorrow")
    assert result(scenario) == (
        "Allie is down as home sick tomorrow. Her drop-off and pick-up are coming off the calendar."
    )
    assert cards(scenario) == []
    assert (
        "Allie's home sick tomorrow. Your day: 10 am Dentist, 2 pm Planning. Say which to "
        "move." in scenario.inbox("Erin")
    )
    assert "Allie's home sick tomorrow. Nothing on your calendar to move." in scenario.inbox(
        "Husband"
    )
    signals = scenario.app.db.query(
        "SELECT member_id FROM energy_signals WHERE source = 'child.sick_day' ORDER BY member_id"
    )
    assert {r["member_id"] for r in signals} == {
        scenario.member("Erin").id,
        scenario.member("Husband").id,
    }
    await scenario.run_periodic("little.daycare")
    assert cards(scenario) == []  # nothing goes back on for a sick day


async def test_a_sick_day_counts_only_with_the_switch_on(scenario: Scenario, at_two: None) -> None:
    allie = her_week(scenario)
    husband = scenario.member("Husband")
    scenario.app.store.update_settings(husband, husband.id, tracking={"child_sick_day": False})
    await daycare(scenario).sick(scenario.member("Erin"), allie, clock.now().date())
    signals = scenario.app.db.query(
        "SELECT member_id FROM energy_signals WHERE source = 'child.sick_day'"
    )
    assert [r["member_id"] for r in signals] == [scenario.member("Erin").id]
    again = await daycare(scenario).sick(scenario.member("Erin"), allie, clock.now().date())
    assert again == "Allie is already down as home sick today."


async def test_the_daycare_page_sets_her_week(scenario: Scenario, at_two: None) -> None:
    allie = allie_little(scenario)
    erin = scenario.member("Erin")
    async with web_client(scenario) as client:
        token = await sign_in(scenario, client, "Erin")
        page = await client.get("/children/daycare")
        assert "Save her week" in page.text
        sent = await client.post(
            "/children/daycare",
            data={"csrf": token, "child": str(allie.id), "drop_at_0": "08:15",
                  "drop_by_0": str(erin.id), "pick_at_0": "16:30", "pick_by_0": ""},
        )  # fmt: skip
        assert sent.status_code == 303
        assert "Saved." in await flash(client, "/children/daycare")
    (monday,) = daycare(scenario).week(allie.id).values()
    assert (monday.weekday, monday.drop_at, monday.drop_by, monday.pick_by) == (
        0,
        time(8, 15),
        erin.id,
        None,
    )


# ----- KL7: her steps on the cook screen ---------------------------------------------------


RICE = [
    ("T", "Madicen Family Cookbook"),
    ("H1", "Sides"),
    *recipe(
        "Rice",
        ["1 Cup rice", "2 Cups water"],
        ["Rinse the rice until the water runs clear.", "Pour the rice in.",
         "Cover and simmer 18 minutes."],
    ),
]  # fmt: skip


async def cook_rice_to(scenario: Scenario, site: httpx.AsyncClient, step: int) -> dict[str, Any]:
    scenario.primary.queue_tool_call("start_cooking", {"recipe": "rice", "scale": ""})
    scenario.primary.queue_structured(lines(["rice", "water"]))
    await scenario.say("Erin", "Let's make rice")
    scenario.primary.queue_structured({"jobs": []})
    for said in ("all here", "skip prep", f"go to step {step}"):
        await scenario.say("Erin", said)
    return (await site.get("/session/state")).json()


async def test_a_parent_tags_a_step_as_hers(
    scenario: Scenario, site: httpx.AsyncClient, at_two: None
) -> None:
    allie_little(scenario)
    load(scenario.app.services, RICE)
    csrf = await sign_in(scenario, site, "Erin")
    (rice,) = scenario.app.services.get(keys.recipes).all()
    page = (await site.get(f"/recipes/{rice.id}")).text
    assert unescape(page).count("Make it Allie's step") == len(rice.steps)  # RC11: by the pencil
    sent = await site.post(f"/recipes/{rice.id}/kid", data={"csrf": csrf, "step": "1"})
    assert sent.status_code == 303
    page = await flash(site, f"/recipes/{rice.id}")
    assert "Marked as Allie&#39;s step." in page or "Marked as Allie's step." in unescape(page)
    assert '<span class="chip">Allie\'s step</span>' in unescape(page)
    assert unescape(page).count("Not Allie's step") == 1
    assert sent.headers["location"].endswith("#step-2")
    kid_steps = scenario.app.services.get(keys.kid_steps)
    assert kid_steps.tagged(rice) == {1}
    await site.post(f"/recipes/{rice.id}/kid", data={"csrf": csrf, "step": "1"})
    assert kid_steps.tagged(rice) == set()  # a second tap takes it off


async def test_only_her_parents_tag_steps(scenario: Scenario, at_two: None) -> None:
    allie_little(scenario)
    load(scenario.app.services, RICE)
    (rice,) = scenario.app.services.get(keys.recipes).all()
    gran = scenario.app.store.create_member(SYSTEM, "Gran", Role.MEMBER)
    with pytest.raises(PermissionError):
        scenario.app.services.get(keys.kid_steps).toggle(gran, rice, 1)


async def test_her_step_shows_big_with_her_name(
    scenario: Scenario, site: httpx.AsyncClient, at_two: None
) -> None:
    allie_little(scenario)
    load(scenario.app.services, RICE)
    await sign_in(scenario, site, "Erin")
    (rice,) = scenario.app.services.get(keys.recipes).all()
    scenario.app.services.get(keys.kid_steps).toggle(scenario.member("Erin"), rice, 1)
    state = await cook_rice_to(scenario, site, 2)
    assert state["step"]["kid"] == "Allie"
    view = unescape((await site.get("/session/cook/view")).text)
    assert 'class="cook-text cook-kid"' in view
    assert "Allie: Pour the rice in." in view
    nothing_counted = scenario.app.db.query("SELECT * FROM little_kid_steps")
    assert len(nothing_counted) == 1  # the tag alone: no record of her doing it


async def test_an_untagged_step_is_unchanged(
    scenario: Scenario, site: httpx.AsyncClient, at_two: None
) -> None:
    allie_little(scenario)
    load(scenario.app.services, RICE)
    await sign_in(scenario, site, "Erin")
    state = await cook_rice_to(scenario, site, 2)
    assert "kid" not in state["step"]
    view = (await site.get("/session/cook/view")).text
    assert "cook-kid" not in view and "Allie:" not in view


# ----- KL8: calm stories -------------------------------------------------------------------

STORY = (
    "Allie is at the park. She goes down the slide. Whee! Then Mama says, five more minutes. "
    "Allie takes a big breath. She says bye-bye, swings. She holds Mama's hand, and they walk "
    "home together."
)


async def write_story(scenario: Scenario, moment: str = "leaving the park") -> str:
    scenario.primary.queue_tool_call(
        "calm_story", {"action": "write", "child": "", "moment": moment}
    )
    scenario.primary.queue_structured({"story": STORY})
    scenario.primary.queue_text(STORY)
    await scenario.say("Erin", f"Can you write Allie a story about {moment}?")
    return result(scenario)


async def test_the_router_gets_her_nickname_and_the_moment_only(
    scenario: Scenario, at_two: None
) -> None:
    allie_little(scenario)
    said = await write_story(scenario)
    assert STORY in said and "isn't saved unless" in said
    (call,) = [r for r in scenario.primary.requests if r.op == "structured"]
    assert "Her name: Allie" in call.prompt and "leaving the park" in call.prompt
    sent = (call.system + call.prompt).casefold()
    for private in ("alex", "2026", "aug", "months", "years old", "born", "tylenol"):
        assert private not in sent, private
    assert not call.images


async def test_a_story_is_not_kept_by_default(scenario: Scenario, at_two: None) -> None:
    allie_little(scenario)
    await write_story(scenario)
    assert scenario.app.db.query("SELECT * FROM little_calm_stories") == []
    assert scenario.app.services.get(keys.calm_stories).kept(scenario.member("Erin")) == []


async def test_a_kept_story_lists_and_deletes(scenario: Scenario, at_two: None) -> None:
    allie_little(scenario)
    await write_story(scenario)
    scenario.primary.queue_tool_call("calm_story", {"action": "keep", "child": "", "moment": ""})
    scenario.primary.queue_text("Kept.")
    await scenario.say("Erin", "Keep it")
    assert result(scenario) == (
        "Kept Allie's story about leaving the park. It's on the Calm stories page."
    )
    async with web_client(scenario) as client:
        csrf = await sign_in(scenario, client, "Erin")
        page = unescape((await client.get("/children/stories")).text)
        assert "Allie: leaving the park" in page and "Whee!" in page
        (kept,) = scenario.app.services.get(keys.calm_stories).kept(scenario.member("Erin"))
        sent = await client.post("/children/stories", data={"csrf": csrf, "id": str(kept.id)})
        assert sent.status_code == 303
        assert "No stories kept yet." in await flash(client, "/children/stories")
    assert scenario.app.db.query("SELECT * FROM little_calm_stories") == []


async def test_keep_with_nothing_written(scenario: Scenario, at_two: None) -> None:
    allie_little(scenario)
    scenario.primary.queue_tool_call("calm_story", {"action": "keep", "child": "", "moment": ""})
    scenario.primary.queue_text("")
    await scenario.say("Erin", "keep it")
    assert result(scenario) == "There's no story waiting to keep: write one first."


async def test_her_pages_are_on_her_card_while_shes_little(
    scenario: Scenario, site: httpx.AsyncClient, at_two: None
) -> None:
    erin = scenario.member("Erin")
    allie = scenario.app.store.create_child(
        erin, "Alex", BORN, nickname="Allie", pronouns="she", guardians=adults(scenario.app.store)
    )
    children = scenario.app.services.get(keys.children)
    children.turn_on(erin, allie.id, "baby")
    await sign_in(scenario, site, "Erin")
    assert "/children/daycare" not in (await site.get("/children")).text  # not little yet
    children.turn_on(erin, allie.id, "little")
    page = (await site.get("/children")).text
    for label, url in PAGES:
        assert f'href="{url}"><span class="g-tile-name">{label}</span>' in page  # WS11: tiles
