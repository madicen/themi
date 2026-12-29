"""IN16c: a machine two services have. An admin says whether it's one they have, sees what each
service can report, and chooses. Everything known about it stays: a wash that's going is the
same wash, and a chore the new service can't see stays until a person does it. The other
service is a made-up hub that has everything in the house."""

from __future__ import annotations

from datetime import timedelta

import httpx
import pytest

from tests.fakes.roborock import FakeRoborock
from tests.fakes.thinq import TOKEN, FakeThinq
from tests.fixtures.web import csrf_of, flash, sign_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_laundry import WASHER, laundry_room, pushed
from tests.scenarios.test_laundry import tasks as chores
from tests.scenarios.test_vacuum import robot, seen
from themi import clock
from themi.accounts import Device
from themi_home import keys
from themi_home.machine_readings import FAULT, NOT_DOCKED, STUCK, VacuumReading
from themi_home.machines import FINISHED, RUNNING, STATE, CycleReading, Machines, Reading

__all__ = ["laundry_room", "robot"]

HUB = "acme_hub"
VACUUM_SEES = frozenset({STUCK, NOT_DOCKED, FAULT})  # nothing about its water


class Hub:
    provider = HUB
    name = "Acme Hub"

    def __init__(self, scenario: Scenario) -> None:
        self.machines: Machines = scenario.app.services.get(keys.machines)
        self.machines.add(self)

    def reports(self, device: Device) -> frozenset[str]:
        return VACUUM_SEES if device.appliance == "vacuum" else frozenset({STATE})

    async def read(self, device: Device) -> Reading:
        return CycleReading(None)

    def finds(self, scenario: Scenario, name: str, appliance: str) -> Device | None:
        return self.machines.link(scenario.member("Erin"), HUB, f"hub.{name}", name, appliance)

    async def washer(self, state: str) -> None:
        (device,) = self.machines.devices("washer")
        assert device.provider == HUB
        await self.machines.heard(device, CycleReading(state))

    async def vacuum(self, word: str, problems: dict[str, str]) -> None:
        (device,) = self.machines.devices("vacuum")
        assert device.provider == HUB
        await self.machines.needs(device, VacuumReading(word, problems, VACUUM_SEES))


@pytest.fixture
def hub(scenario: Scenario) -> Hub:
    return Hub(scenario)


def way(scenario: Scenario, provider: str, appliance: str) -> int:
    return next(
        s.id
        for s in scenario.app.store.device_sources()
        if (s.provider, s.appliance) == (provider, appliance)
    )


async def choose(site: httpx.AsyncClient, source_id: int, what: str, **data: object) -> str:
    page = await site.get("/accounts?open=machines")
    answer = await site.post(
        f"/family/machines/{source_id}/{what}", data={"csrf": csrf_of(page.text), **data}
    )
    assert answer.headers["location"] == "/accounts?open=machines#machines"
    return await flash(site, "/accounts?open=machines")


async def the_same(scenario: Scenario, hub: Hub, appliance: str) -> int:
    """The hub has a machine the household has, and an admin said so. Its id there."""
    (mine,) = hub.machines.devices(appliance)
    assert hub.finds(scenario, "Machine", appliance) is None
    source_id = way(scenario, HUB, appliance)
    scenario.app.store.source_is(scenario.member("Erin"), source_id, mine.id)
    return source_id


async def test_a_machine_that_may_be_one_they_have_is_asked_about(
    scenario: Scenario, site: httpx.AsyncClient, laundry_room: FakeThinq, hub: Hub
) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    assert "Where machines are read from" not in (await site.get("/accounts")).text
    (washer,) = hub.machines.devices("washer")
    assert hub.finds(scenario, "Whirly", "washer") is None  # and it isn't guessed
    assert hub.machines.devices("washer") == [washer]
    page = (await site.get("/accounts?open=machines")).text
    assert "Acme Hub has a washer: Whirly" in page and "1 to answer" in page
    assert "Yes, it's Washer (LG ThinQ)" in page and "No, it's another one" in page

    source_id = way(scenario, HUB, "washer")
    page = await choose(site, source_id, "same", device=washer.id)
    assert "Washer is still read from LG ThinQ." in page
    assert "Can't tell: how long is left." in page and "Read it from Acme Hub" in page
    page = await choose(site, source_id, "use")
    assert "Washer is read from Acme Hub from now on." in page
    (now,) = hub.machines.devices("washer")
    assert (now.id, now.name, now.provider) == (washer.id, "Washer", HUB)
    assert "Not read from here: Washer." in page  # LG's own row

    # Linking LG again finds nothing new
    page = await site.get("/accounts")
    await site.post("/family/thinq/link", data={"csrf": csrf, "token": TOKEN, "country": "US"})
    assert len(hub.machines.devices("washer")) == 1 and hub.machines.waiting() == []
    # Said by mistake: it's asked about again, then added as a machine of its own
    assert "is read from that one now" in await choose(site, source_id, "apart")
    await choose(site, way(scenario, "lg_thinq", "washer"), "apart")
    page = await choose(site, way(scenario, "lg_thinq", "washer"), "new")
    assert len(hub.machines.devices("washer")) == 2
    assert "Where machines are read from" not in page


async def test_only_an_admin_chooses(
    scenario: Scenario, site: httpx.AsyncClient, laundry_room: FakeThinq, hub: Hub
) -> None:
    source_id = await the_same(scenario, hub, "washer")
    csrf = await sign_in(scenario, site, "Husband")
    assert "Where machines are read from" not in (await site.get("/accounts")).text
    for what in ("same", "new", "use", "apart"):
        answer = await site.post(f"/family/machines/{source_id}/{what}", data={"csrf": csrf})
        assert answer.status_code == 403


async def test_changed_in_the_middle_of_a_wash_its_one_wash_and_one_chore(
    scenario: Scenario, laundry_room: FakeThinq, hub: Hub
) -> None:
    erin = scenario.member("Erin")
    source_id = await the_same(scenario, hub, "washer")
    await pushed(scenario, laundry_room, WASHER, "RUNNING")
    scenario.app.store.use_device_source(erin, source_id)
    clock.advance(timedelta(minutes=10))
    await hub.washer(RUNNING)
    clock.advance(timedelta(minutes=30))
    await pushed(scenario, laundry_room, WASHER, "END")  # still linked, and not listened to
    assert chores(scenario) == []
    await hub.washer(FINISHED)
    # Going back: LG says it's finished too, which isn't another finish
    scenario.app.store.use_device_source(erin, way(scenario, "lg_thinq", "washer"))
    await pushed(scenario, laundry_room, WASHER, "END")
    assert [title for title, _, _ in chores(scenario)] == ["Move the wet load to the dryer"]
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM appliance_cycles") == 1
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM laundry_loads") == 1


async def test_a_chore_the_new_service_cant_see_stays_until_someone_does_it(
    scenario: Scenario, robot: FakeRoborock, hub: Hub
) -> None:
    erin = scenario.member("Erin")
    source_id = await the_same(scenario, hub, "vacuum")
    await seen(scenario, robot, "clean_water_empty")
    scenario.app.store.use_device_source(erin, source_id)
    for word in ("docked", "cleaning", "docked"):
        await hub.vacuum(word, {})
    ((title, status, assignee),) = chores(scenario)
    assert (title, status) == ("Refill the vacuum's clean water", "open")

    task_id = scenario.app.db.scalar("SELECT id FROM tasks")
    board = scenario.app.services.get(keys.vacuum).board
    await board.complete(task_id, scenario.app.store.get_member(assignee))
    await hub.vacuum("docked", {})
    # Back on Roborock, the next time it's out of water is a chore of its own
    scenario.app.store.use_device_source(erin, way(scenario, "roborock", "vacuum"))
    await seen(scenario, robot, "docked")
    await seen(scenario, robot, "clean_water_empty")
    assert [(t, s) for t, s, _ in chores(scenario)] == [(title, "done"), (title, "open")]


async def test_going_back_the_first_service_says_whether_its_gone(
    scenario: Scenario, robot: FakeRoborock, hub: Hub
) -> None:
    erin = scenario.member("Erin")
    source_id = await the_same(scenario, hub, "vacuum")
    await seen(scenario, robot, "clean_water_empty")
    scenario.app.store.use_device_source(erin, source_id)
    await hub.vacuum("docked", {})
    scenario.app.store.use_device_source(erin, way(scenario, "roborock", "vacuum"))
    await seen(scenario, robot, "docked")
    assert [status for _, status, _ in chores(scenario)] == ["cancelled"]


async def test_unlinking_the_one_its_read_from_goes_to_the_other(
    scenario: Scenario, robot: FakeRoborock, hub: Hub
) -> None:
    (vacuum,) = hub.machines.devices("vacuum")
    await the_same(scenario, hub, "vacuum")
    await seen(scenario, robot, "clean_water_empty")
    await scenario.app.services.get(keys.roborock).unlink()
    (now,) = hub.machines.devices("vacuum")
    assert (now.id, now.name, now.provider) == (vacuum.id, vacuum.name, HUB)
    assert [status for _, status, _ in chores(scenario)] == ["open"]
    assert [s.provider for s in scenario.app.store.device_sources()] == [HUB]
