"""FX: the family's LG fridge, read through LG ThinQ (the fake grows the real fridge's
profile and state, read 2026-12-07). The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.thinq import TOKEN, FakeThinq
from tests.fakes.wiring import connector_options
from tests.fixtures.family import SeededFamily
from tests.scenarios.harness import Scenario
from themi.app import family_modules
from themi.config import available_modules
from themi.core import keys
from themi.modules.groups import guests, members
from themi_home.connectors.thinq.fridge import OPEN, SHUT
from themi_home.fridge_device import FridgeDevice, LgFridgeModule
from themi_home.groups import FRIDGE, HOME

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
    modules = [m for m in family_modules(**options) if not isinstance(m, LgFridgeModule)]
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
