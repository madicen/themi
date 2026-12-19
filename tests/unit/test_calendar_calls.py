"""F103c (bug #359): which calendar events are video calls."""

from __future__ import annotations

from typing import Any
from zoneinfo import ZoneInfo

import pytest

from themi_google.connectors.gcal import busy

MEET = {"hangoutLink": "https://meet.google.com/x"}


def read(location: str, link: dict[str, Any]) -> dict[str, Any]:
    found = busy._entry(  # pyright: ignore[reportPrivateUsage]
        {
            "id": "e1",
            "summary": "Game day",
            "location": location,
            "start": {"dateTime": "2026-10-21T14:00:00-07:00"},
            "end": {"dateTime": "2026-10-21T15:00:00-07:00"},
            **link,
        },
        ZoneInfo("America/Los_Angeles"),
    )
    assert found is not None
    return found


@pytest.mark.parametrize(
    ("location", "link", "call"),
    [
        ("1 Oak St, Springfield", MEET, False),
        ("Room 4B", MEET, False),
        ("Teams Sports Bar", MEET, False),
        ("", MEET, True),
        ("", {}, False),
        ("Zoom", MEET, True),
        ("Microsoft Teams Meeting", {}, True),
        ("https://us02web.zoom.us/j/123", {}, True),
    ],
)
def test_a_real_place_is_somewhere_to_go(location: str, link: dict[str, Any], call: bool) -> None:
    assert read(location, link)["video"] is call
