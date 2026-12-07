"""FX1: the family's LG fridge, as ThinQ reported it on 2026-12-07, read into fields."""

from __future__ import annotations

from tests.fakes.thinq import fridge_payload
from themi_home.connectors.thinq.fridge import (
    SHUT,
    FridgeReading,
    SetTemperature,
    fields,
    push_fields,
    reading,
)


def test_the_real_report_reads_into_every_field() -> None:
    found = reading(fridge_payload("state"))
    assert found == FridgeReading(
        door=SHUT,
        set_to={
            "FRIDGE": SetTemperature("FRIDGE", 37, 3, "F"),
            "FREEZER": SetTemperature("FREEZER", -2, None, "F"),
            "CONVERTIBLE": SetTemperature("CONVERTIBLE", 37, 3, "F"),
        },
        water_filter_percent=31,
        fresh_air_filter_percent=0,
        modes={"express_mode": False, "power_save": True, "sabbath": False},
    )
    assert found.set_to["FREEZER"].degrees() == (-2, "F")
    assert found.set_to["FREEZER"].degrees("C") == (-2, "F")  # only °F reported: said so
    assert found.set_to["FRIDGE"].degrees("C") == (3, "C")


def test_a_partial_push_names_only_what_changed() -> None:
    said = push_fields(
        {
            "pushType": "DEVICE_STATUS",
            "deviceId": "x",
            "deviceType": "DEVICE_REFRIGERATOR",
            "report": {"doorStatus": [{"doorState": "OPEN", "locationName": "MAIN"}]},
        }
    )
    assert said == {"door": "OPEN"}


def test_push_codes_are_fields() -> None:
    def code(word: str) -> dict[str, str]:
        return push_fields({"pushType": "DEVICE_PUSH", "deviceId": "x", "pushCode": word})

    assert code("DOOR_IS_OPEN") == {"door": "OPEN"}
    assert code("TIME_TO_CHANGE_WATER_FILTER") == {"water_filter_state": "REPLACE"}
    assert code("TIME_TO_CHANGE_FILTER") == {"fresh_air_filter_state": "REPLACE"}
    assert code("SOMETHING_NEW") == {}


def test_the_older_list_fills_in_and_odd_reports_say_nothing() -> None:
    assert fields(
        {"temperature": [{"locationName": "FREEZER", "unit": "C", "targetTemperature": -18}]}
    ) == {
        "set.FREEZER.C": "-18",
        "unit.FREEZER": "C",
    }
    assert fields([]) == {} and fields(None) == {}


def test_what_the_real_fridge_can_set() -> None:
    """FX5: from the profile read 2026-12-07: express freeze and the three set temperatures;
    no rapid freeze, express fridge or fresh-air mode."""
    from themi_home.connectors.thinq.fridge import Range, writable

    can = writable(fridge_payload("profile"))
    assert can.switches == ("express_mode",)
    assert can.fresh_air_words == ()
    assert can.temperatures["FRIDGE"] == {"F": Range(33, 43), "C": Range(1, 7)}
    assert can.temperatures["FREEZER"] == {"F": Range(-7, 5), "C": Range(-23, -15)}
    drawer = can.temperatures["CONVERTIBLE"]
    assert drawer["F"].values() == [30, 33, 37, 41]
    assert drawer["C"].values() == [-1, 1, 3, 5]


def test_only_its_payloads_are_allowed() -> None:
    from themi_home.connectors.thinq.fridge import (
        allowed_payload,
        fresh_air_payload,
        switch_payload,
        temperature_payload,
    )

    assert allowed_payload(switch_payload("express_mode", True))
    assert allowed_payload(switch_payload("rapid_freeze", False))
    assert allowed_payload(temperature_payload("FREEZER", "C", -18))
    assert allowed_payload(fresh_air_payload("AUTO"))
    assert not allowed_payload(switch_payload("power_save", True))  # read-only
    assert not allowed_payload(
        {"temperatureInUnits": {"locationName": "FRIDGE", "targetTemperatureF": True}}
    )
    assert not allowed_payload({"refrigeration": {"freshAirFilter": ""}})
    assert not allowed_payload([])
