"""IN17a: Home Assistant's address, its messages, and what its states mean."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from tests.fakes.home_assistant import ADDRESS, TOKEN, FakeHomeAssistant, settle
from tests.fixtures.family import SeededFamily
from themi.outside import Home
from themi.storage.secrets import Secret
from themi_home.connectors.homeassistant.account import (
    LEFT,
    STATE,
    HomeAssistantAccount,
    clean_address,
)
from themi_home.connectors.homeassistant.link import (
    Changes,
    Entity,
    HomeAssistantError,
    Link,
    TokenRefused,
)
from themi_home.connectors.homeassistant.readings import likely, minutes_left, offered
from themi_home.connectors.homeassistant.wire import _Straight

NOW = datetime(2026, 10, 21, 16, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("typed", "address"),
    [
        ("homeassistant.local:8123", "http://homeassistant.local:8123"),
        (" http://192.168.1.5:8123/lovelace/0 ", "http://192.168.1.5:8123"),
        ("https://home.example.org", "https://home.example.org"),
        ("http://[fd00::5]:8123", "http://[fd00::5]:8123"),
    ],
)
def test_the_address_as_typed(typed: str, address: str) -> None:
    assert clean_address(typed) == address


@pytest.mark.parametrize("typed", ["", "ftp://ha", "http://", "http://a:b@ha", "http://ha:port"])
def test_what_isnt_an_address(typed: str) -> None:
    with pytest.raises(HomeAssistantError, match="isn't an address"):
        clean_address(typed)


async def test_plain_http_only_goes_to_the_house(
    family: SeededFamily, fake_home_assistant: FakeHomeAssistant
) -> None:
    points_to = ["192.168.1.5"]
    account = HomeAssistantAccount(
        family.db,
        family.store.cipher,
        fake_home_assistant.connect,
        home=lambda: Home(lambda _: points_to),
    )
    for outside in ("http://203.0.113.9:8123", "http://8.8.8.8"):
        with pytest.raises(HomeAssistantError, match="needs to start with https"):
            await account.link(family.erin, outside, TOKEN)
    assert fake_home_assistant.addresses == [] and not account.linked()
    await account.link(family.erin, "http://ha.example.org:8123", TOKEN)
    assert TOKEN.encode() not in bytes(family.db.scalar("SELECT token FROM home_assistant"))
    # The name came to point somewhere else: the token isn't sent there
    points_to[:] = ["203.0.113.9"]
    with pytest.raises(HomeAssistantError, match="needs to start with https"):
        await account.open()
    assert len(fake_home_assistant.addresses) == 1
    await account.link(family.erin, "https://ha.example.org", TOKEN)  # encrypted, so it may


def test_its_never_sent_to_another_address() -> None:
    connecting = _Straight("ws://homeassistant.local:8123/api/websocket")
    moved = Exception("302")
    assert connecting.process_redirect(moved) is moved


async def test_only_what_changed_is_sent(fake_home_assistant: FakeHomeAssistant) -> None:
    fake_home_assistant.set("sensor.a", "run", friendly_name="A", program="cotton")
    link = await Link.open(fake_home_assistant.connect, ADDRESS, Secret(TOKEN))
    heard: list[Changes] = []

    async def told(changes: Changes) -> None:
        heard.append(changes)

    await link.subscribe({"sensor.a", "sensor.not_there"}, told)
    await link.ping()
    fake_home_assistant.set("sensor.a", "end")
    wire = fake_home_assistant.wires[0]
    wire.event({"c": {"sensor.a": {"-": {"a": ["program"]}}, "sensor.b": {"+": {"s": "x"}}}})
    fake_home_assistant.remove("sensor.a")
    await settle()
    full = {"friendly_name": "A", "program": "cotton"}
    assert [c.now for c in heard] == [
        [Entity("sensor.a", "run", full)],
        [Entity("sensor.a", "end", full)],
        [Entity("sensor.a", "end", {"friendly_name": "A"})],
        [],
    ]
    assert heard[-1].gone == ["sensor.a"]
    await link.close()
    assert not link.alive and wire.ended


async def test_a_wrong_token_and_a_call_themi_doesnt_make(
    fake_home_assistant: FakeHomeAssistant,
) -> None:
    with pytest.raises(TokenRefused):
        await Link.open(fake_home_assistant.connect, ADDRESS, Secret("wrong"))
    link = await Link.open(fake_home_assistant.connect, ADDRESS, Secret(TOKEN))
    with pytest.raises(HomeAssistantError, match="doesn't send that"):
        await link._ask("call_service", domain="lock", service="unlock")
    for entity, action in (("vacuum.r", "stop"), ("vacuum.r", "send_command"),
                           ("lock.door", "start"), ("lawn_mower.m", "start")):  # fmt: skip
        with pytest.raises(HomeAssistantError, match="doesn't send that"):
            await link.tell_vacuum(entity, action)
    assert fake_home_assistant.asked == []
    fake_home_assistant.drop()
    with pytest.raises(HomeAssistantError, match="isn't answering"):
        await link.ping()
    await link.close()


@pytest.mark.parametrize(
    ("state", "unit", "minutes"),
    [
        ("42", "min", 42),
        ("90", "s", 2),
        ("1.5", "h", 90),
        ("42", None, None),  # of what?
        ("1:05:00", None, 65),
        ("0:42", None, 42),
        ((NOW + timedelta(minutes=30)).isoformat(), None, 30),
        ((NOW - timedelta(minutes=30)).isoformat(), None, None),  # the last one's end
        ("2026-10-21T17:00:00", None, None),  # in whose time?
        ("unknown", "min", None),
        ("unavailable", None, None),
        ("soon", None, None),
    ],
)
def test_minutes_left(state: str, unit: str | None, minutes: int | None) -> None:
    attributes = {"unit_of_measurement": unit} if unit else {}
    assert minutes_left(Entity("sensor.left", state, attributes), NOW) == minutes


def test_likely_ones_are_suggested_first() -> None:
    washer = Entity("sensor.washer_state", "idle", {"friendly_name": "Washer state"})
    dish = Entity("sensor.dishwasher_state", "run", {"friendly_name": "Dishwasher state"})
    mode = Entity("sensor.a_mode", "eco")
    found = offered([mode, dish, washer], STATE, "washer")
    assert found == [washer, dish, mode]
    assert not likely(dish, STATE, "washer") and likely(dish, STATE, "dishwasher")
    ends = Entity("sensor.washer_end", "unknown", {"device_class": "timestamp"})
    assert offered([ends, washer], LEFT, "washer") == [ends]
