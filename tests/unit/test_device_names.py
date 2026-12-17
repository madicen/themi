"""F101j (bug #355): a device without the maker's serial number at the end of its name."""

from __future__ import annotations

import pytest

from themi.accounts.device_names import household_names, without_serial


@pytest.mark.parametrize(
    ("name", "external", "said"),
    [
        ("Robin - ABC7225298", "ABC7225298", "Robin"),
        ("Whoosh - SFU8011679h", "SFU8011679", "Whoosh"),  # the label has a letter more
        ("Mochi's box (abc7225298)", "ABC7225298", "Mochi's box"),
        ("CatGenie", "CGR0000001", "CatGenie"),
        ("Feeder 2", "bf21337", "Feeder 2"),
        ("Robin - ABC7225298", "XYZ0000001", "Robin - ABC7225298"),  # not the maker's own
        ("ABC7225298", "ABC7225298", "ABC7225298"),  # nothing else to call it
        ("Washer 12345", "1234", "Washer 12345"),
    ],
)
def test_a_name_loses_only_the_makers_serial(name: str, external: str, said: str) -> None:
    assert without_serial(name, external) == said


def test_two_that_would_share_a_name_keep_theirs() -> None:
    devices = [(1, "Box - AAA1111111", "AAA1111111"), (2, "box - BBB2222222", "BBB2222222"),
               (3, "Robin - CCC3333333", "CCC3333333")]  # fmt: skip
    assert household_names(devices) == {1: "Box - AAA1111111", 2: "box - BBB2222222", 3: "Robin"}
