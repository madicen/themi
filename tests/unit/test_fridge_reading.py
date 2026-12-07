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
