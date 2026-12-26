"""FX: the family's LG fridge, read through LG ThinQ (the fake grows the real fridge's
profile and state, read 2026-12-07). The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.thinq import TOKEN, FakeThinq
from tests.fakes.wiring import connector_options, family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import web_client
from tests.integration.test_wall_screen import frame, with_wall
from tests.scenarios.harness import Scenario
from tests.scenarios.test_appliance_status import tool_names, tool_result
from themi import clock
from themi.config import available_modules
from themi.energy.model import EnergyModel
from themi.modules.groups import guests, members
from themi_home import keys
from themi_home.connectors.thinq.client import ThinqError
from themi_home.connectors.thinq.fridge import OPEN, SHUT
from themi_home.fridge_controls import MINUS
from themi_home.fridge_device import FridgeDevice, FridgePreferences, LgFridgeModule
from themi_home.fridge_filters import FridgeFilters
from themi_home.groups import FRIDGE, HOME
from themi_home.maintenance import Item, Maintenance
from themi_home.wall_alerts import WallAlert, answer_alert
from themi_home.wall_view import WallView

FRIDGE_ID, WASHER = "lg-fridge-1", "lg-washer-1"


def fridge(scenario: Scenario) -> FridgeDevice:
    found = scenario.app.services.maybe(keys.fridge_device)
    assert found is not None
    return found


async def link_kitchen(scenario: Scenario, fake: FakeThinq) -> FakeThinq:
    """The fridge and the washer, linked and read once, pushes connected."""
    fake.add_device(FRIDGE_ID, "DEVICE_REFRIGERATOR", "Refrigerator", "2REF11EIDA__4")
    fake.add_device(WASHER, "DEVICE_WASHER", "Washer")
    watcher = scenario.app.services.get(keys.thinq)
    await watcher.link(scenario.member("Erin"), TOKEN, "US")
    await scenario.run_periodic("devices.thinq")
    await scenario.run_periodic("devices.thinq_push")
    return fake


@pytest.fixture
async def kitchen(scenario: Scenario, fake_thinq: FakeThinq) -> FakeThinq:
    return await link_kitchen(scenario, fake_thinq)


async def pushed(
    scenario: Scenario, fake: FakeThinq, report: object = None, code: str = ""
) -> None:
    fake.push_fridge(FRIDGE_ID, report, code=code)
    await scenario.run_periodic("devices.thinq_push")


# ----- FX1 ---------------------------------------------------------------------------------


async def test_the_fridge_maps_itself_and_is_read(scenario: Scenario, kitchen: FakeThinq) -> None:
    watcher = scenario.app.services.get(keys.thinq)
    assert {d.name: d.appliance for d in watcher.devices()} == {
        "Refrigerator": "fridge",
        "Washer": "washer",
    }
    found = fridge(scenario).reading()
    assert found.door == SHUT and found.water_filter_percent == 31
    assert found.set_to["FREEZER"].f == -2
    heard = fridge(scenario).heard()
    assert heard is not None and heard[1] == "poll"
    device = fridge(scenario).device()
    assert device is not None and device.id not in watcher.states()  # no run state for it
    profile = await fridge(scenario).profile()
    assert profile is not None and "DOOR_IS_OPEN" in profile["notification"]["push"]
    calls = len(kitchen.calls)
    await fridge(scenario).profile()
    assert len(kitchen.calls) == calls  # read once, kept


async def test_a_partial_push_changes_only_the_door(scenario: Scenario, kitchen: FakeThinq) -> None:
    before = fridge(scenario).values()
    await pushed(scenario, kitchen, {"doorStatus": [{"doorState": "OPEN", "locationName": "MAIN"}]})
    after = fridge(scenario).values()
    assert after == {**before, "door": "OPEN"}
    assert fridge(scenario).reading().door == OPEN
    heard = fridge(scenario).heard()
    assert heard is not None and heard[1] == "push"
    await pushed(scenario, kitchen, code="TIME_TO_CHANGE_WATER_FILTER")
    assert fridge(scenario).reading().water_filter_state == "REPLACE"


async def test_a_fridge_linked_before_the_module_maps_itself_once(
    scenario: Scenario, kitchen: FakeThinq
) -> None:
    watcher = scenario.app.services.get(keys.thinq)
    device = fridge(scenario).device()
    assert device is not None
    scenario.app.store.set_device_appliance(scenario.member("Erin"), device.id, None)
    watcher._mapped = False  # as after a restart with the module newly on
    watcher.push.reset()  # polling, not pushes
    await scenario.run_periodic("devices.thinq")
    assert fridge(scenario).device() is not None
    listed = kitchen.calls.count("GET /devices")
    watcher._last_poll = None
    await scenario.run_periodic("devices.thinq")
    assert kitchen.calls.count("GET /devices") == listed  # once


@pytest.fixture
async def without_module(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_thinq: FakeThinq
) -> AsyncIterator[Scenario]:
    options = connector_options(thinq=fake_thinq, timezone=family.family.timezone)
    modules = [m for m in family_modules(options) if not isinstance(m, LgFridgeModule)]
    scenario = Scenario(family, fake_telegram, thinq=fake_thinq, modules=modules)
    await scenario.start()
    try:
        yield scenario
    finally:
        await scenario.stop()


async def test_without_the_module_the_fridge_stays_not_used(
    without_module: Scenario, fake_thinq: FakeThinq
) -> None:
    await link_kitchen(without_module, fake_thinq)
    watcher = without_module.app.services.get(keys.thinq)
    assert {d.name: d.appliance for d in watcher.devices()} == {
        "Refrigerator": None,
        "Washer": "washer",
    }
    assert without_module.app.services.maybe(keys.fridge_device) is None
    assert "GET /devices/lg-fridge-1/profile" not in fake_thinq.calls


def test_the_modules_page_has_it_under_fridge_and_in_home() -> None:
    known = available_modules()
    assert "lg_fridge" in members(FRIDGE, known)
    assert "lg_fridge" in guests(HOME, known)
    assert known["thinq"].title == "LG ThinQ"
    assert known["thinq"].summary == "The LG washer, dryer and fridge."


# ----- FX2: asking about the fridge --------------------------------------------------------


async def ask(scenario: Scenario, text: str) -> str:
    scenario.primary.queue_tool_call("appliance_status", {"appliance": "fridge"})
    scenario.primary.queue_text("Here.")
    await scenario.say("Erin", text)
    return tool_result(scenario)


async def test_the_door_and_what_its_set_to_read_live(
    scenario: Scenario, kitchen: FakeThinq
) -> None:
    clock.advance(timedelta(minutes=5))
    kitchen.fridge(FRIDGE_ID, door="OPEN", set_f={"FREEZER": 0})
    said = await ask(scenario, "Is the fridge door shut?")
    assert said.startswith("Refrigerator (fridge), read just now: the door is open (since 9:05 am")
    assert "set to: the fridge 37°F, the freezer 0°F, the flex drawer 37°F" in said
    assert "doesn't report its actual temperature" in said  # set to, never is
    assert "the water filter has about 31% left" in said
    assert "appliance_status" in {t.name for t in scenario.primary.last_request.tools}


async def test_the_filter_asking_for_a_change(scenario: Scenario, kitchen: FakeThinq) -> None:
    await pushed(scenario, kitchen, code="TIME_TO_CHANGE_WATER_FILTER")
    kitchen.fridge(FRIDGE_ID, water=4)
    said = await ask(scenario, "How's the water filter?")
    assert "the water filter has about 4% left (the fridge says it's time to change it)" in said


async def test_as_last_seen_when_lg_cant_be_reached(scenario: Scenario, kitchen: FakeThinq) -> None:
    clock.advance(timedelta(hours=2))
    kitchen.offline(FRIDGE_ID)
    said = await ask(scenario, "What's the freezer set to?")
    assert said.startswith("Refrigerator (fridge): couldn't be read just now. As of 9 am today:")
    assert "the freezer -2°F" in said


async def test_never_seen(scenario: Scenario, kitchen: FakeThinq) -> None:
    scenario.app.db.execute("DELETE FROM fridge_readings")
    scenario.app.db.execute("DELETE FROM fridge_heard")
    kitchen.offline(FRIDGE_ID)
    said = await ask(scenario, "Is the fridge door shut?")
    assert said.startswith("Refrigerator (fridge): couldn't be read just now, and Themi hasn't")


# ----- FX3: the door left open -------------------------------------------------------------

OPEN_REPORT = {"doorStatus": [{"doorState": "OPEN", "locationName": "MAIN"}]}
SHUT_REPORT = {"doorStatus": [{"doorState": "CLOSE", "locationName": "MAIN"}]}


@pytest.fixture
async def wall_kitchen(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_thinq: FakeThinq
) -> AsyncIterator[Scenario]:
    scenario = with_wall(family, fake_telegram, thinq=fake_thinq)
    await scenario.start()
    try:
        await link_kitchen(scenario, fake_thinq)
        yield scenario
    finally:
        await scenario.stop()


def card(scenario: Scenario) -> WallAlert | None:
    found = [a for a in WallView(scenario.app.services).alerts() if a.kind == "fridge"]
    return found[0] if found else None


async def minutes_on(scenario: Scenario, minutes: float) -> list[str]:
    """Let the minutes pass, a minute at a time, as the door job does; what was sent."""
    before = len(scenario.telegram.calls_in_order("sendMessage"))
    for _ in range(int(minutes)):
        clock.advance(timedelta(minutes=1))
        await scenario.run_periodic("fridge.door")
        await scenario.advance()
    return [p["text"] for _, p in scenario.telegram.calls_in_order("sendMessage")[before:]]


async def door(scenario: Scenario, fake: FakeThinq, report: object) -> list[str]:
    """A door push; what was sent because of it (urgent: at once)."""
    before = len(scenario.telegram.calls_in_order("sendMessage"))
    await pushed(scenario, fake, report)
    await scenario.advance()
    return [p["text"] for _, p in scenario.telegram.calls_in_order("sendMessage")[before:]]


async def test_the_card_at_3_minutes_and_the_message_at_10(
    wall_kitchen: Scenario, fake_thinq: FakeThinq
) -> None:
    s = wall_kitchen
    await pushed(s, fake_thinq, OPEN_REPORT)
    assert await minutes_on(s, 2) == [] and card(s) is None
    await minutes_on(s, 1)
    shown = card(s)
    assert shown is not None
    assert (shown.label, shown.sub, shown.counts) == (
        "The fridge door is open",
        "Open since 9:00",
        "up",
    )
    assert shown.numerals == "3:00" and shown.sound == "got-it"
    assert [b.label for b in shown.buttons] == ["Got it"]
    async with web_client(s) as client:
        await frame(s, client)
        part = (await client.get("/wall/part/alerts", headers={"HX-Request": "true"})).text
    assert "The fridge door is open" in part and 'data-alert="fridge-door-1"' in part
    sent = await minutes_on(s, 7)
    assert sent == ["The fridge door has been open 10 minutes."] * 2  # Erin and Husband
    assert await minutes_on(s, 20) == []  # once per opening
    assert await door(s, fake_thinq, SHUT_REPORT) == ["The fridge door is shut now."] * 2
    assert card(s) is None


async def test_got_it_holds_the_message_until_30_minutes_on(
    wall_kitchen: Scenario, fake_thinq: FakeThinq
) -> None:
    s = wall_kitchen
    await pushed(s, fake_thinq, OPEN_REPORT)
    await minutes_on(s, 4)
    shown = card(s)
    assert shown is not None
    answer_alert(s.app.services, shown.key, "got_it")
    assert card(s) is None
    assert await minutes_on(s, 29) == []  # no 10-minute message after Got it
    sent = await minutes_on(s, 1)
    assert sent == ["The fridge door is still open: 34 minutes now."] * 2
    assert await minutes_on(s, 30) == []  # once more, only once
    assert await door(s, fake_thinq, SHUT_REPORT) == ["The fridge door is shut now."] * 2


async def test_shut_before_3_minutes_says_nothing(
    wall_kitchen: Scenario, fake_thinq: FakeThinq
) -> None:
    s = wall_kitchen
    await pushed(s, fake_thinq, OPEN_REPORT)
    await minutes_on(s, 2)
    await pushed(s, fake_thinq, SHUT_REPORT)
    assert await minutes_on(s, 15) == [] and card(s) is None
    rows = s.app.db.query("SELECT opened_at, closed_at, how FROM fridge_door_openings")
    assert len(rows) == 1 and rows[0]["closed_at"] and rows[0]["how"] == "push"


async def test_seen_by_polling_says_at_least(wall_kitchen: Scenario, fake_thinq: FakeThinq) -> None:
    s = wall_kitchen
    watcher = s.app.services.get(keys.thinq)
    watcher.push.reset()  # no pushes: polled every 5 minutes
    fake_thinq.fridge(FRIDGE_ID, door="OPEN")
    watcher._last_poll = None
    await s.run_periodic("devices.thinq")
    await minutes_on(s, 3)
    shown = card(s)
    assert shown is not None and shown.sub == "Open since at least 9:00"
    sent = await minutes_on(s, 7)
    assert sent == ["The fridge door has been open at least 10 minutes."] * 2


async def test_the_fridges_own_door_code_counts_at_once(
    wall_kitchen: Scenario, fake_thinq: FakeThinq
) -> None:
    s = wall_kitchen
    await pushed(s, fake_thinq, code="DOOR_IS_OPEN")
    await minutes_on(s, 3)
    assert card(s) is not None


async def test_only_those_with_fridge_alerts_on(
    wall_kitchen: Scenario, fake_thinq: FakeThinq
) -> None:
    s = wall_kitchen
    husband = s.member("Husband")
    s.app.store.save_preferences(husband, husband.id, FridgePreferences, fridge_alerts=False)
    await pushed(s, fake_thinq, OPEN_REPORT)
    await minutes_on(s, 10)
    assert [t for t in s.inbox("Erin") if "fridge door" in t] == [
        "The fridge door has been open 10 minutes."
    ]
    assert not [t for t in s.inbox("Husband") if "fridge door" in t]
    await pushed(s, fake_thinq, SHUT_REPORT)
    await s.advance()
    assert s.inbox("Erin")[-1] == "The fridge door is shut now."
    assert not [t for t in s.inbox("Husband") if "fridge door" in t]


async def test_left_open_12_minutes_then_shut(
    wall_kitchen: Scenario, fake_thinq: FakeThinq
) -> None:
    """The scenario: nobody's in the kitchen; the wall, then a message, then shut."""
    s = wall_kitchen
    await pushed(s, fake_thinq, OPEN_REPORT)
    sent = await minutes_on(s, 12)
    assert sent == ["The fridge door has been open 10 minutes."] * 2
    shown = card(s)
    assert shown is not None and shown.numerals == "12:00"
    assert await door(s, fake_thinq, SHUT_REPORT) == ["The fridge door is shut now."] * 2
    assert card(s) is None
    row = s.app.db.one("SELECT opened_at, closed_at FROM fridge_door_openings")
    assert row is not None and row["closed_at"] > row["opened_at"]


async def test_the_door_kind_is_declared(scenario: Scenario, kitchen: FakeThinq) -> None:
    energy = scenario.app.services.energy
    assert isinstance(energy, EnergyModel)
    assert energy.kinds.row("fridge_door") == "neither"


# ----- FX4 ---------------------------------------------------------------------------------


def maintenance(scenario: Scenario) -> Maintenance:
    found = scenario.app.services.maybe(keys.maintenance)
    assert found is not None
    return found


def filters(scenario: Scenario) -> FridgeFilters:
    found = fridge(scenario).filters
    assert found is not None
    return found


def named(scenario: Scenario, name: str) -> list[Item]:
    return [i for i in maintenance(scenario).items() if i.name == name]


def fridge_runs(scenario: Scenario) -> list[tuple[str, str, int | None, str | None]]:
    return [
        (r["name"], r["done_on"], r["done_by"], r["notes"])
        for r in scenario.app.db.query(
            "SELECT i.name, r.done_on, r.done_by, r.notes FROM maintenance_runs r "
            "JOIN maintenance_items i ON i.id = r.item_id ORDER BY r.id"
        )
    ]


async def polled(scenario: Scenario, fake: FakeThinq, **report: Any) -> None:
    fake.fridge(FRIDGE_ID, **report)
    scenario.app.services.get(keys.thinq)._last_poll = None
    await scenario.run_periodic("devices.thinq")


async def test_the_filter_items_are_made_once(scenario: Scenario, kitchen: FakeThinq) -> None:
    assert len(named(scenario, "Fridge water filter")) == 1
    assert len(named(scenario, "Fridge fresh-air filter")) == 1  # the real fridge has one
    water = named(scenario, "Fridge water filter")[0]
    assert water.created_by is None and water.interval_days == 180
    assert water.first_due == maintenance(scenario).today() + timedelta(days=180)
    filters(scenario).ensure()
    await polled(scenario, kitchen, water=30)
    assert len(named(scenario, "Fridge water filter")) == 1


async def test_an_item_the_family_has_is_matched(scenario: Scenario, kitchen: FakeThinq) -> None:
    m = maintenance(scenario)
    scenario.app.db.execute("DELETE FROM fridge_filter_items")
    scenario.app.db.execute("DELETE FROM maintenance_items")
    theirs, _ = await m.set(scenario.member("Erin"), "Fridge water filter", interval_days=365)
    filters(scenario).ensure()
    assert [i.id for i in m.items() if "water" in i.name] == [theirs.id]
    assert filters(scenario).filter_of(theirs) is not None


async def test_one_a_person_removed_isnt_made_again(scenario: Scenario, kitchen: FakeThinq) -> None:
    m = maintenance(scenario)
    await m.remove(named(scenario, "Fridge water filter")[0], scenario.member("Erin"))
    filters(scenario).ensure()
    assert named(scenario, "Fridge water filter") == []


async def test_no_fresh_air_item_without_one(scenario: Scenario, fake_thinq: FakeThinq) -> None:
    fake_thinq.add_device(FRIDGE_ID, "DEVICE_REFRIGERATOR", "Refrigerator", "2REF11EIDA__4")
    del fake_thinq.states[FRIDGE_ID]["refrigeration"]["freshAirFilterRemainPercent"]
    watcher = scenario.app.services.get(keys.thinq)
    await watcher.link(scenario.member("Erin"), TOKEN, "US")
    await scenario.run_periodic("devices.thinq")
    assert fridge(scenario).reading().water_filter_percent == 31
    assert named(scenario, "Fridge water filter") != []
    assert named(scenario, "Fridge fresh-air filter") == []


async def test_due_by_the_fridge_at_10_percent(scenario: Scenario, kitchen: FakeThinq) -> None:
    m = maintenance(scenario)
    water = named(scenario, "Fridge water filter")[0]
    await polled(scenario, kitchen, water=31, fresh_air=80)
    assert m.due() == []  # 31% left, and its 180 days are far off
    await polled(scenario, kitchen, water=10)
    assert [i.id for i in m.due()] == [water.id]


async def test_due_when_the_fridge_asks_for_a_change(
    scenario: Scenario, kitchen: FakeThinq
) -> None:
    await polled(scenario, kitchen, water=40, fresh_air=80)
    await pushed(scenario, kitchen, code="TIME_TO_CHANGE_WATER_FILTER")
    assert [i.name for i in maintenance(scenario).due()] == ["Fridge water filter"]


async def test_not_heard_from_for_a_day_goes_back_to_the_interval(
    scenario: Scenario, kitchen: FakeThinq
) -> None:
    await polled(scenario, kitchen, water=5, fresh_air=80)
    assert [i.name for i in maintenance(scenario).due()] == ["Fridge water filter"]
    kitchen.offline(FRIDGE_ID)
    clock.advance(timedelta(days=1, minutes=1))
    assert maintenance(scenario).due() == []


async def test_one_a_person_changed_isnt_due_by_an_old_reading(
    scenario: Scenario, kitchen: FakeThinq
) -> None:
    """Michael, 2026-12-25: they changed the fresh-air filter and ticked its task, and it came
    back every morning. The fridge goes on counting the old filter, at 0%, until someone
    resets it there. A tick counts until the fridge has read a filter with some life in it."""
    m = maintenance(scenario)
    await polled(scenario, kitchen, water=40, fresh_air=0)
    air = named(scenario, "Fridge fresh-air filter")[0]
    assert [i.id for i in m.due()] == [air.id]
    await m.log(air, scenario.member("Erin"), m.today())
    for _ in range(3):
        clock.advance(timedelta(days=1))
        await polled(scenario, kitchen, water=40, fresh_air=0)
        assert m.due() == []
    # its 180 days still count, whatever the fridge says
    clock.advance(timedelta(days=180))
    await polled(scenario, kitchen, water=40, fresh_air=0)
    assert [i.id for i in m.due()] == [air.id]


async def test_resetting_the_fridge_is_a_step_of_the_task(
    scenario: Scenario, kitchen: FakeThinq
) -> None:
    """Michael, 2026-12-25: "Add the reset as a step in the task". LG lets nothing but the
    fridge itself reset a filter."""
    m = maintenance(scenario)
    air = named(scenario, "Fridge fresh-air filter")[0]
    assert air.guide == ("Put in the new filter", "Reset the air filter on the fridge itself")
    water = named(scenario, "Fridge water filter")[0]
    assert water.guide[-1] == "Reset the water filter on the fridge itself"
    await polled(scenario, kitchen, water=40, fresh_air=0)
    await scenario.run_periodic("maintenance.offer")
    task = m.open_task(named(scenario, "Fridge fresh-air filter")[0])
    assert task is not None and tuple(task.steps) == air.guide


async def test_the_reset_step_is_given_once_and_after_the_familys_own(
    scenario: Scenario, kitchen: FakeThinq
) -> None:
    m, erin, db = maintenance(scenario), scenario.member("Erin"), scenario.app.db
    # as before F113e: one item with the family's own steps, one with none
    await m.set(erin, "Fridge water filter", guide=["Twist the old one out"])
    db.execute("UPDATE maintenance_items SET guide = '[]' WHERE name LIKE '%fresh-air%'")
    db.execute("UPDATE fridge_filter_items SET reset_step = 0")
    filters(scenario).ensure()
    assert named(scenario, "Fridge water filter")[0].guide == (
        "Twist the old one out", "Reset the water filter on the fridge itself",
    )  # fmt: skip
    assert len(named(scenario, "Fridge fresh-air filter")[0].guide) == 2
    # one they take out stays out
    await m.set(erin, "Fridge water filter", guide=["Twist the old one out"])
    filters(scenario).ensure()
    assert named(scenario, "Fridge water filter")[0].guide == ("Twist the old one out",)


async def test_after_a_reset_the_fridges_word_counts_again(
    scenario: Scenario, kitchen: FakeThinq
) -> None:
    m = maintenance(scenario)
    await polled(scenario, kitchen, water=40, fresh_air=0)
    air = named(scenario, "Fridge fresh-air filter")[0]
    await m.log(air, scenario.member("Erin"), m.today())
    clock.advance(timedelta(days=1))
    await polled(scenario, kitchen, water=40, fresh_air=100)  # reset, a day late
    clock.advance(timedelta(days=30))
    await polled(scenario, kitchen, water=40, fresh_air=9)
    assert [i.id for i in m.due()] == [air.id]


async def test_the_fridge_asking_again_after_a_change_isnt_due(
    scenario: Scenario, kitchen: FakeThinq
) -> None:
    m = maintenance(scenario)
    await polled(scenario, kitchen, water=40, fresh_air=80)
    await pushed(scenario, kitchen, code="TIME_TO_CHANGE_WATER_FILTER")
    water = named(scenario, "Fridge water filter")[0]
    clock.advance(timedelta(minutes=1))
    await m.log(water, scenario.member("Erin"), m.today())
    assert m.due() == []
    clock.advance(timedelta(minutes=1))
    await pushed(scenario, kitchen, code="WATER_FILTER_RESET_COMPLETE")
    clock.advance(timedelta(days=20))
    await pushed(scenario, kitchen, code="TIME_TO_CHANGE_WATER_FILTER")
    assert [i.id for i in m.due()] == [water.id]


async def test_a_new_filter_is_logged_once_by_nobody(
    scenario: Scenario, kitchen: FakeThinq
) -> None:
    await polled(scenario, kitchen, water=20)
    await polled(scenario, kitchen, water=100)
    await polled(scenario, kitchen, water=99)
    today = maintenance(scenario).today().isoformat()
    assert fridge_runs(scenario) == [
        (
            "Fridge water filter",
            today,
            None,
            "Logged by the fridge: the filter reads 100% (a new one).",
        )
    ]


async def test_a_persons_log_the_same_day_isnt_doubled(
    scenario: Scenario, kitchen: FakeThinq
) -> None:
    m = maintenance(scenario)
    await polled(scenario, kitchen, water=20)
    water = named(scenario, "Fridge water filter")[0]
    await m.log(water, scenario.member("Erin"), m.today(), "LT1000P")
    await polled(scenario, kitchen, water=100)
    erin = scenario.member("Erin").id
    assert fridge_runs(scenario) == [
        ("Fridge water filter", m.today().isoformat(), erin, "LT1000P")
    ]


async def offered_water(scenario: Scenario, fake: FakeThinq) -> str:
    """The water filter at 5% and offered; whose it is."""
    await polled(scenario, fake, water=5, fresh_air=80)
    await scenario.run_periodic("maintenance.offer")
    await scenario.app.outbox.flush()
    task = maintenance(scenario).open_task(named(scenario, "Fridge water filter")[0])
    assert task is not None and task.assignee is not None
    return scenario.app.store.get_member(task.assignee).name


def to_buy(scenario: Scenario, name: str) -> list[str]:
    buying = scenario.app.services.get(keys.buying)
    return [i.name for i in buying.lists.things_to_buy(scenario.member(name)).open_items]


async def test_the_offer_adds_one_to_buy(scenario: Scenario, kitchen: FakeThinq) -> None:
    who = await offered_water(scenario, kitchen)
    said = await scenario.tap(who, "Add one to buy")
    assert "Fridge water filter" in to_buy(scenario, who)
    assert said


async def test_the_one_to_buy_is_named_from_their_notes(
    scenario: Scenario, kitchen: FakeThinq
) -> None:
    m = maintenance(scenario)
    water = named(scenario, "Fridge water filter")[0]
    await m.log(water, scenario.member("Erin"), m.today() - timedelta(days=200), "LT1000P")
    who = await offered_water(scenario, kitchen)
    await scenario.tap(who, "Add one to buy")
    assert "Fridge water filter (LT1000P)" in to_buy(scenario, who)


async def test_a_new_filter_finishes_the_offer(scenario: Scenario, kitchen: FakeThinq) -> None:
    who = await offered_water(scenario, kitchen)
    water = named(scenario, "Fridge water filter")[0]
    await polled(scenario, kitchen, water=100)
    assert maintenance(scenario).open_task(water) is None
    assert [r[2] for r in fridge_runs(scenario)] == [None]
    assert who


# ----- FX5 ---------------------------------------------------------------------------------


async def control(scenario: Scenario, text: str, args: dict[str, Any]) -> str:
    """Erin asks; the model calls fridge_control; what the tool answered."""
    scenario.primary.queue_tool_call("fridge_control", args)
    scenario.primary.queue_text("Over to you.")
    await scenario.say("Erin", text)
    return tool_result(scenario)


def pending(scenario: Scenario) -> dict[str, Any] | None:
    return scenario.app.db.one("SELECT * FROM pending_actions WHERE category = 'fridge_control'")


async def test_express_freeze_waits_for_a_yes(scenario: Scenario, kitchen: FakeThinq) -> None:
    await control(
        scenario,
        "Turn on express freeze, we just did a big shop",
        {"setting": "express_freeze", "on": True},
    )
    assert "fridge_control" in tool_names(scenario)
    assert kitchen.controls == []  # nothing sent before yes
    action = pending(scenario)
    assert action is not None and action["status"] == "pending"
    await scenario.tap("Erin", "Go ahead")
    assert kitchen.controls == [(FRIDGE_ID, {"refrigeration": {"expressMode": True}})]
    assert scenario.edits("Erin")[-1]["text"].endswith(
        "turn on the fridge's express freeze\nDone. Turned express freeze on. "
        "The fridge reads express freeze on now."
    )
    assert fridge(scenario).reading().modes["express_mode"] is True


async def test_express_freeze_off(scenario: Scenario, kitchen: FakeThinq) -> None:
    kitchen.fridge(FRIDGE_ID, express=True)
    await control(scenario, "Turn express freeze off", {"setting": "express_freeze", "on": False})
    await scenario.tap("Erin", "Go ahead")
    assert kitchen.controls == [(FRIDGE_ID, {"refrigeration": {"expressMode": False}})]


async def test_set_the_fridge_to_36(scenario: Scenario, kitchen: FakeThinq) -> None:
    await control(
        scenario,
        "Set the fridge to 36",
        {"setting": "temperature", "part": "fridge", "degrees": 36},
    )
    assert kitchen.controls == []
    await scenario.tap("Erin", "Go ahead")
    assert kitchen.controls == [
        (FRIDGE_ID, {"temperatureInUnits": {"locationName": "FRIDGE", "targetTemperatureF": 36}})
    ]
    assert scenario.edits("Erin")[-1]["text"].endswith(
        "et the fridge to 36°F\nDone. Set the fridge to 36°F. The fridge reads 36°F now."
    )


async def test_in_celsius(scenario: Scenario, kitchen: FakeThinq) -> None:
    await control(
        scenario,
        "Set the freezer to -18 C",
        {"setting": "temperature", "part": "freezer", "degrees": -18, "unit": "C"},
    )
    await scenario.tap("Erin", "Go ahead")
    assert kitchen.controls == [
        (FRIDGE_ID, {"temperatureInUnits": {"locationName": "FREEZER", "targetTemperatureC": -18}})
    ]


async def test_out_of_range_is_refused_with_the_range(
    scenario: Scenario, kitchen: FakeThinq
) -> None:
    said = await control(
        scenario,
        "Set the freezer to 10",
        {"setting": "temperature", "part": "freezer", "degrees": 10},
    )
    assert f"The freezer goes from {MINUS}7 to 5°F." in said
    said = await control(
        scenario,
        "Set the fridge to 0 C",
        {"setting": "temperature", "part": "fridge", "degrees": 0, "unit": "C"},
    )
    assert "The fridge goes from 1 to 7°C." in said
    assert pending(scenario) is None and kitchen.controls == []


async def test_the_flex_drawer_takes_only_its_steps(scenario: Scenario, kitchen: FakeThinq) -> None:
    said = await control(
        scenario,
        "Set the flex drawer to 36",
        {"setting": "temperature", "part": "flex drawer", "degrees": 36},
    )
    assert "The flex drawer takes 30, 33, 37 or 41°F." in said  # the Leftovers place (FR1)
    await control(
        scenario,
        "Set the flex drawer to 33",
        {"setting": "temperature", "part": "flex drawer", "degrees": 33},
    )
    assert pending(scenario) is not None


async def test_what_this_fridge_lacks_is_refused_in_words(
    scenario: Scenario, kitchen: FakeThinq
) -> None:
    said = await control(scenario, "Turn on rapid freeze", {"setting": "rapid_freeze"})
    assert "This fridge has no rapid freeze that Themi can set." in said
    said = await control(
        scenario,
        "Put the fresh-air filter on auto",
        {"setting": "fresh_air_filter", "mode": "auto"},
    )
    assert "This fridge's fresh-air filter has no setting Themi can change." in said
    assert pending(scenario) is None and kitchen.controls == []


async def test_a_fresh_air_word_not_in_the_profile(scenario: Scenario, kitchen: FakeThinq) -> None:
    profile = kitchen.profiles[FRIDGE_ID]["property"]["refrigeration"]
    profile["freshAirFilter"] = {
        "type": "enum",
        "mode": ["r", "w"],
        "value": {"r": ["AUTO", "POWER", "OFF"], "w": ["AUTO", "POWER", "OFF"]},
    }
    scenario.app.db.execute("DELETE FROM fridge_profiles")  # read again
    said = await control(
        scenario,
        "Put the fresh-air filter on turbo",
        {"setting": "fresh_air_filter", "mode": "turbo"},
    )
    assert "The fresh-air filter's settings are auto, power, off." in said
    await control(
        scenario,
        "Put the fresh-air filter on power",
        {"setting": "fresh_air_filter", "mode": "power"},
    )
    await scenario.tap("Erin", "Go ahead")
    assert kitchen.controls == [(FRIDGE_ID, {"refrigeration": {"freshAirFilter": "POWER"}})]


async def test_the_client_refuses_any_other_payload(scenario: Scenario, kitchen: FakeThinq) -> None:
    account = scenario.app.services.get(keys.thinq).account
    for payload in (
        {"operation": {"washerOperationMode": "START"}},
        {"refrigeration": {"expressMode": "yes"}},
        {"refrigeration": {"expressMode": True, "rapidFreeze": True}},
        {"powerSave": {"powerSaveEnabled": True}},
        {"temperatureInUnits": {"locationName": "GARAGE", "targetTemperatureF": 36}},
        {"temperatureInUnits": {"locationName": "FRIDGE", "targetTemperatureF": 36, "x": 1}},
    ):
        with pytest.raises(ThinqError):
            await account.control(FRIDGE_ID, payload)
    assert kitchen.controls == []
    assert not any("control" in c for c in kitchen.calls)


async def test_offline_the_action_fails(scenario: Scenario, kitchen: FakeThinq) -> None:
    await control(scenario, "Turn on express freeze", {"setting": "express_freeze"})
    kitchen.offline(FRIDGE_ID)
    await scenario.tap("Erin", "Go ahead")
    action = pending(scenario)
    assert action is not None and action["status"] == "failed"
    assert kitchen.controls == []


# ----- FX6 ---------------------------------------------------------------------------------


async def hours_on(scenario: Scenario, hours: float) -> list[str]:
    """Five minutes at a time: the ThinQ poll (hourly, with pushes connected) and the quiet
    check; what was sent."""
    before = len(scenario.telegram.calls_in_order("sendMessage"))
    for _ in range(round(hours * 12)):
        clock.advance(timedelta(minutes=5))
        await scenario.run_periodic("devices.thinq")
        await scenario.run_periodic("fridge.offline")
        await scenario.advance()
    return [p["text"] for _, p in scenario.telegram.calls_in_order("sendMessage")[before:]]


QUIET = "Themi hasn't heard from the fridge for 2 hours. It may have lost power or Wi-Fi."
BACK = "Themi can hear the fridge again."


async def test_heard_from_every_hour_says_nothing(scenario: Scenario, kitchen: FakeThinq) -> None:
    """And nothing about too warm: the fridge reports no current temperature (FX1)."""
    assert await hours_on(scenario, 5) == []


async def test_two_hours_quiet_then_back(scenario: Scenario, kitchen: FakeThinq) -> None:
    kitchen.offline(FRIDGE_ID)  # LG answers: "not connected"
    assert await hours_on(scenario, 1.9) == []
    sent = await hours_on(scenario, 0.2)
    assert sent == [QUIET] * 2  # Erin and her husband, fridge alerts on
    assert await hours_on(scenario, 3) == []  # once per outage
    kitchen.fridge(FRIDGE_ID)  # it's back
    assert await hours_on(scenario, 1) == [BACK] * 2
    assert await hours_on(scenario, 1) == []


async def test_a_second_outage_is_told_again(scenario: Scenario, kitchen: FakeThinq) -> None:
    kitchen.offline(FRIDGE_ID)
    await hours_on(scenario, 2.1)
    kitchen.fridge(FRIDGE_ID)
    await hours_on(scenario, 1)
    kitchen.offline(FRIDGE_ID)
    assert await hours_on(scenario, 2.1) == [QUIET] * 2


async def test_only_those_with_fridge_alerts_on_and_back_to_those_told(
    scenario: Scenario, kitchen: FakeThinq
) -> None:
    husband = scenario.member("Husband")
    scenario.app.store.save_preferences(husband, husband.id, FridgePreferences, fridge_alerts=False)
    kitchen.offline(FRIDGE_ID)
    assert await hours_on(scenario, 2.1) == [QUIET]
    scenario.app.store.save_preferences(husband, husband.id, FridgePreferences, fridge_alerts=True)
    kitchen.fridge(FRIDGE_ID)
    assert await hours_on(scenario, 1) == [BACK]


async def test_lg_down_for_every_device_says_nothing(
    scenario: Scenario, kitchen: FakeThinq
) -> None:
    kitchen.down = True
    assert await hours_on(scenario, 4) == []
    kitchen.down = False
    assert await hours_on(scenario, 1) == []  # heard again: nothing was told, nothing to say


async def test_the_quiet_rides_the_door_kind(scenario: Scenario, kitchen: FakeThinq) -> None:
    kitchen.offline(FRIDGE_ID)
    await hours_on(scenario, 2.1)
    kinds = {
        r["kind"]
        for r in scenario.app.db.query("SELECT kind FROM outbox WHERE text LIKE 'Themi hasn%'")
    }
    assert kinds == {"fridge_door"}
