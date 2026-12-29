"""IN17a: a household's machines read through its own Home Assistant, with none of the makers'
links on. An admin links it, chooses which entities say how each machine is, and says what a
word Themi doesn't know means; the chores are the ones every brand brings. It restarts, drops
the connection and loses an entity, and nothing but what was chosen is asked for or kept."""

from __future__ import annotations

from datetime import timedelta

import httpx
import pytest

from tests.fakes.home_assistant import ADDRESS, TOKEN, FakeHomeAssistant, settle
from tests.fakes.roborock import FakeRoborock
from tests.fixtures.web import csrf_of, flash, sign_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_laundry import tasks as chores
from tests.scenarios.test_trips import approve, at, planned, staged
from tests.scenarios.test_vacuum import robot
from themi import clock
from themi_home import keys
from themi_home.connectors.homeassistant import HomeAssistantWatcher
from themi_home.connectors.homeassistant.account import LEFT, STATE, WHY
from themi_home.machine_readings import CantRead, CycleReading

__all__ = ["robot"]

WASHER, LEFT_ID, VACUUM = "sensor.washer_state", "sensor.washer_time_remaining", "vacuum.robbie"


@pytest.fixture
def house(fake_home_assistant: FakeHomeAssistant) -> FakeHomeAssistant:
    """A house with a washer, a vacuum, and plenty that's nobody's business."""
    fake = fake_home_assistant
    fake.set(WASHER, "idle", friendly_name="Washer state")
    fake.set(LEFT_ID, "unknown", friendly_name="Washer time remaining", device_class="timestamp")
    fake.set("sensor.washer_power", "2.1", unit_of_measurement="W", friendly_name="Washer power")
    fake.set(VACUUM, "docked", friendly_name="Robbie")
    fake.set("sensor.robbie_error", "none", friendly_name="Robbie error")
    fake.set("person.erin", "home", friendly_name="Erin")
    fake.set("binary_sensor.hall_motion", "on", device_class="motion", friendly_name="Hall")
    fake.set("sensor.erin_phone_sleep_confidence", "82", friendly_name="Erin's phone")
    fake.set("sensor.thermostat_mode", "eco", friendly_name="Thermostat mode")
    return fake


def watching(scenario: Scenario) -> HomeAssistantWatcher:
    return scenario.app.services.get(keys.home_assistant)


async def link(scenario: Scenario) -> HomeAssistantWatcher:
    watcher = watching(scenario)
    await watcher.link(scenario.member("Erin"), ADDRESS, TOKEN)
    return watcher


async def washer(scenario: Scenario) -> HomeAssistantWatcher:
    watcher = await link(scenario)
    chosen = {STATE: WASHER, LEFT: LEFT_ID}
    assert await watcher.add(scenario.member("Erin"), "Washer", "washer", chosen)
    return watcher


async def says(scenario: Scenario, house: FakeHomeAssistant, entity: str, state: str) -> None:
    clock.advance(timedelta(minutes=5))
    house.set(entity, state)
    await heard(scenario)


async def heard(scenario: Scenario) -> None:
    """All it has said so far is read: the job asks for an answer, which comes after."""
    await scenario.run_periodic("devices.home_assistant")


async def tended(scenario: Scenario, minutes: int = 1) -> None:
    for _ in range(minutes):
        clock.advance(timedelta(minutes=1))
        await scenario.run_periodic("devices.home_assistant")


def told(scenario: Scenario) -> list[str]:
    rows = scenario.app.db.query("SELECT text FROM outbox WHERE kind = 'home_assistant'")
    return [r["text"] for r in rows]


async def test_linking_and_choosing_from_the_accounts_page(
    scenario: Scenario, site: httpx.AsyncClient, house: FakeHomeAssistant
) -> None:
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/accounts")).text
    assert "one that isn't an" in page and "refuses http:// to anywhere outside your home" in page
    form = {"csrf": csrf_of(page), "address": ADDRESS, "token": TOKEN}
    await site.post("/family/home-assistant/link", data=form)
    page = await flash(site, "/accounts?open=home-assistant")
    assert "Linked Home Assistant." in page and TOKEN not in page

    page = (await site.get("/family/home-assistant/add/washer")).text
    assert "Washer state (now: idle)" in page and "Washer time remaining" in page
    assert "Thermostat mode" in page  # nothing is guessed: it's only further down
    assert page.index("Washer state") < page.index("Thermostat mode")
    for private in ("Erin's phone", "Hall", "person.erin", "Washer power"):
        assert private not in page
    form = {"csrf": csrf_of(page), "kind": "washer", "name": "Washer", "state": WASHER}
    await site.post("/family/home-assistant/machines", data={**form, "left": LEFT_ID})
    page = await flash(site, "/accounts?open=home-assistant")
    assert "Themi reads Washer from Home Assistant now." in page
    assert f"How it is: {WASHER}" in page
    assert "A direct Roborock link tells Themi more" not in page  # only beside a vacuum

    # What isn't offered can't be chosen by hand
    await site.post("/family/home-assistant/machines", data={**form, "state": "person.erin"})
    assert "Not saved: Choose what says how the washer is." in await flash(site, "/accounts")


async def test_only_an_admin_links_or_chooses(
    scenario: Scenario, site: httpx.AsyncClient, house: FakeHomeAssistant
) -> None:
    await washer(scenario)
    csrf = await sign_in(scenario, site, "Husband")
    house.asked.clear()
    assert "Home Assistant" not in (await site.get("/accounts")).text
    for page in ("add/washer", "machines/1"):
        assert (await site.get(f"/family/home-assistant/{page}")).status_code == 403
    for action in ("link", "unlink", "machines", "machines/1", "machines/1/remove",
                   "machines/1/word"):  # fmt: skip
        answer = await site.post(f"/family/home-assistant/{action}", data={"csrf": csrf})
        assert answer.status_code == 403
    assert house.asked == []


async def test_a_wash_brings_the_laundrys_chore(
    scenario: Scenario, house: FakeHomeAssistant
) -> None:
    await washer(scenario)
    await says(scenario, house, WASHER, "Rinsing")
    house.set(LEFT_ID, (clock.now() + timedelta(minutes=42)).isoformat())
    await heard(scenario)
    (ends,) = scenario.app.db.query("SELECT ends_at FROM appliance_cycles")
    assert ends["ends_at"] is not None
    await says(scenario, house, WASHER, "unknown")  # it can't tell: still the same wash
    await says(scenario, house, WASHER, "unavailable")
    assert chores(scenario) == []
    await says(scenario, house, WASHER, "End")
    assert [t for t, _, _ in chores(scenario)] == ["Move the wet load to the dryer"]


async def test_a_word_nobody_knows_is_asked_about(
    scenario: Scenario, site: httpx.AsyncClient, house: FakeHomeAssistant
) -> None:
    await washer(scenario)
    await says(scenario, house, WASHER, "Anti Crease Hold")
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM appliance_cycles") == 0  # can't tell
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/accounts?open=home-assistant")).text
    assert "It said “anti crease hold”. What does that mean?" in page and "1 to answer" in page
    form = {"csrf": csrf_of(page), "word": "anti crease hold", "means": "running"}
    await site.post("/family/home-assistant/machines/1/word", data=form)
    page = await flash(site, "/accounts?open=home-assistant")
    assert "means running" in page and "to answer" not in page
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM appliance_cycles") == 1  # from now on


async def test_it_restarts_in_the_middle_of_a_wash(
    scenario: Scenario, house: FakeHomeAssistant
) -> None:
    watcher = await washer(scenario)
    await says(scenario, house, WASHER, "run")
    house.restart()
    house.down = True
    await tended(scenario, 3)
    assert not watcher.connected()
    house.down = False
    await tended(scenario)
    assert watcher.connected() and chores(scenario) == []
    house.back()
    await heard(scenario)
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM appliance_cycles") == 1
    # It finished while the connection was down: caught up when it's back
    house.drop()
    house.states[WASHER] = ("finished", {})
    await tended(scenario)
    assert len(chores(scenario)) == 1 and told(scenario) == []


async def test_an_entity_thats_gone_is_told_once_and_another_chosen(
    scenario: Scenario, site: httpx.AsyncClient, house: FakeHomeAssistant
) -> None:
    watcher = await washer(scenario)
    device_id = scenario.app.db.scalar("SELECT id FROM devices")
    house.remove(WASHER)
    await heard(scenario)
    await tended(scenario, 10)
    assert told(scenario) == []  # one that's starting hasn't got everything yet
    await tended(scenario, 30)
    (text,) = told(scenario)
    assert f"doesn't have {WASHER} any more, which Themi read for Washer" in text
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/accounts?open=home-assistant")).text
    assert "Home Assistant doesn't have it any more, so choose another." in page

    house.set("sensor.lg_washer_state", "run", friendly_name="LG washer state")
    page = (await site.get("/family/home-assistant/machines/1")).text
    form = {"csrf": csrf_of(page), "state": "sensor.lg_washer_state", "left": LEFT_ID}
    await site.post("/family/home-assistant/machines/1", data=form)
    page = await flash(site, "/accounts?open=home-assistant")
    assert "choose another" not in page and "sensor.lg_washer_state" in page
    assert scenario.app.db.scalar("SELECT id FROM devices") == device_id  # its history stays
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM appliance_cycles") == 1
    assert watcher.connected()


async def test_nothing_but_whats_chosen_is_asked_for_or_kept(
    scenario: Scenario, house: FakeHomeAssistant
) -> None:
    await washer(scenario)
    await tended(scenario, 3)
    house.set("person.erin", "not_home")
    house.set("binary_sensor.hall_motion", "off")
    await heard(scenario)
    assert {m["type"] for m in house.asked} == {"subscribe_entities", "ping"}
    asked = {e for m in house.asked for e in m.get("entity_ids", [])}
    assert asked == {WASHER, LEFT_ID}
    kept = "\n".join(scenario.app.db._conn.iterdump())
    for private in ("person.erin", "hall_motion", "sleep_confidence", "thermostat", TOKEN):
        assert private not in kept


async def test_the_vacuum_needs_help_and_says_why_when_something_does(
    scenario: Scenario, house: FakeHomeAssistant
) -> None:
    watcher = await link(scenario)
    erin = scenario.member("Erin")
    await watcher.add(erin, "Robbie", "vacuum", {STATE: VACUUM, WHY: "sensor.robbie_error"})
    house.set("sensor.robbie_error", "main_brush_jammed")
    await says(scenario, house, VACUUM, "error")
    assert [t for t, _, _ in chores(scenario)] == ["Check the vacuum"]
    assert await scenario.advance(minutes=5) == [
        "The vacuum needs a look: it says “main brush jammed”. Check it when you can?"
    ]
    await says(scenario, house, VACUUM, "docked")
    assert [s for _, s, _ in chores(scenario)] == ["done"]
    house.set("sensor.robbie_error", "none")
    await says(scenario, house, VACUUM, "error")
    detail = scenario.app.db.scalar("SELECT detail FROM vacuum_problems ORDER BY id DESC")
    assert detail == "it needs help"


async def test_a_vacuum_roborock_has_too_isnt_asked_for_until_its_chosen(
    scenario: Scenario, house: FakeHomeAssistant, robot: FakeRoborock
) -> None:
    watcher, erin = await link(scenario), scenario.member("Erin")
    assert await watcher.add(erin, "Robbie", "vacuum", {STATE: VACUUM}) is None
    assert house.open_wires() == []  # nothing to read, so nothing's open
    store = scenario.app.store
    source = next(s for s in store.device_sources() if s.provider == "home_assistant")
    (vacuum,) = [d for d in store.list_devices() if d.appliance == "vacuum"]
    store.source_is(erin, source.id, vacuum.id)
    store.use_device_source(erin, source.id)
    await tended(scenario)
    assert len(house.open_wires()) == 1 and watcher.connected()


async def test_a_token_that_stops_working_is_told_once(
    scenario: Scenario, site: httpx.AsyncClient, house: FakeHomeAssistant
) -> None:
    watcher = await washer(scenario)
    house.token = "another"
    house.drop()
    await tended(scenario, 5)
    assert len(told(scenario)) == 1 and "no longer accepts Themi's token" in told(scenario)[0]
    tries = len(house.addresses)
    await tended(scenario, 3)
    assert len(house.addresses) == tries  # it isn't tried over and over
    await sign_in(scenario, site, "Erin")
    assert "Link it again" in (await site.get("/accounts")).text
    await watcher.link(scenario.member("Erin"), ADDRESS, "another")
    assert watcher.connected()  # the machine it had is still chosen


async def test_asked_about_a_machine_it_cant_reach(
    scenario: Scenario, house: FakeHomeAssistant
) -> None:
    watcher = await washer(scenario)
    (device,) = scenario.app.store.list_devices()
    reading = await watcher.read(device)
    assert isinstance(reading, CycleReading) and reading.state == "idle"
    house.set(WASHER, "unavailable")
    await heard(scenario)
    with pytest.raises(CantRead, match="isn't answering Home Assistant"):
        await watcher.read(device)
    house.drop()
    await settle()
    with pytest.raises(CantRead, match="Home Assistant isn't answering"):
        await watcher.read(device)


async def test_unlinking_forgets_it_all(scenario: Scenario, house: FakeHomeAssistant) -> None:
    watcher = await washer(scenario)
    await watcher.unlink()
    assert house.open_wires() == [] and scenario.app.store.list_devices() == []
    for table in ("home_assistant", "home_assistant_machines", "home_assistant_entities"):
        assert scenario.app.db.scalar(f"SELECT COUNT(*) FROM {table}") == 0


# ----- IN17b: working the vacuum ------------------------------


async def robbie(scenario: Scenario) -> HomeAssistantWatcher:
    watcher = await link(scenario)
    assert await watcher.add(scenario.member("Erin"), "Robbie", "vacuum", {STATE: VACUUM})
    scenario.app.services.energy.record(scenario.member("Erin"), "text_note", -3, "worn out")
    return watcher


async def fixed(scenario: Scenario, house: FakeHomeAssistant) -> None:
    """It stopped with a problem, and Husband, who has more room, says it's fixed."""
    await says(scenario, house, VACUUM, "error")
    await scenario.advance(minutes=5)
    await scenario.tap("Husband", "Fixed it")


HOME = ("vacuum", "return_to_base", VACUUM)


async def test_the_vacuum_goes_home_with_a_yes(
    scenario: Scenario, house: FakeHomeAssistant
) -> None:
    await robbie(scenario)
    await fixed(scenario, house)
    # Not "clear its alert": there's no way to through Home Assistant
    assert scenario.inbox("Husband")[-1] == (
        "Send the vacuum back to its dock\nGo ahead, or not now?"
    )
    assert house.acted == []
    await scenario.tap("Husband", "Go ahead")
    assert house.acted == [HOME]
    assert scenario.app.db.scalar(
        "SELECT result FROM pending_actions WHERE category = 'vacuum_home'"
    ) == "Sent it back to its dock."  # fmt: skip


async def test_not_now_sends_nothing(scenario: Scenario, house: FakeHomeAssistant) -> None:
    await robbie(scenario)
    await fixed(scenario, house)
    await scenario.tap("Husband", "Not now")
    assert house.acted == []


async def test_with_the_rule_on_it_goes_home_without_asking(
    scenario: Scenario, house: FakeHomeAssistant
) -> None:
    await robbie(scenario)
    scenario.app.services.autonomy.grant_tier2(
        "vacuum_home", via_rule_id=1, by=scenario.member("Erin")
    )
    await fixed(scenario, house)
    assert house.acted == [HOME]
    assert not any("Go ahead" in text for text in scenario.inbox("Husband"))


async def test_it_cleans_while_theyre_away_once_someone_says_yes(
    scenario: Scenario, house: FakeHomeAssistant
) -> None:
    await robbie(scenario)
    await planned(scenario, "We're away Saturday to Tuesday", leaves="saturday", back="tuesday")
    await at(scenario, 25, 11)
    assert house.acted == []  # nobody said yes
    await approve(scenario, staged(scenario, "trip_vacuum")[0])
    await at(scenario, 25, 12)
    assert house.acted == [("vacuum", "start", VACUUM)]


async def test_a_vacuum_that_isnt_answering_is_sent_nowhere(
    scenario: Scenario, house: FakeHomeAssistant
) -> None:
    watcher = await robbie(scenario)
    (device,) = scenario.app.store.list_devices()
    house.set(VACUUM, "unavailable")
    await heard(scenario)
    for go in (watcher.send_home, watcher.start_clean):
        with pytest.raises(CantRead, match="isn't answering"):
            await go(device)
    assert house.acted == []
    house.set(VACUUM, "docked")
    await heard(scenario)
    await watcher.start_clean(device)
    assert house.acted == [("vacuum", "start", VACUUM)]
    house.refuses = "The vacuum's battery is too low"
    with pytest.raises(CantRead, match="battery is too low"):
        await watcher.start_clean(device)
    house.drop()
    await settle()
    with pytest.raises(CantRead, match="Home Assistant isn't answering"):
        await watcher.send_home(device)
