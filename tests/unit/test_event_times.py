"""F111b: an evening event can end after midnight; any other end before its start is a mistake."""

from __future__ import annotations

from datetime import date
from zoneinfo import ZoneInfo

import pytest

from themi.core.tools import ToolFailed
from themi_google.events import parse_when

DAY = date(2026, 12, 22)
TZ = ZoneInfo("America/Los_Angeles")


@pytest.mark.parametrize(
    ("start", "end", "ends"),
    [("23:30", "00:30", (23, 0, 30)), ("18:00", "06:00", (23, 6, 0)), ("10 pm", "1 am", (23, 1, 0)),
     ("22:00", "23:00", (22, 23, 0))],
)  # fmt: skip
def test_the_end(start: str, end: str, ends: tuple[int, int, int]) -> None:
    when = parse_when("2026-12-22", start, end, DAY, TZ)
    assert (when.ends.day, when.ends.hour, when.ends.minute) == ends
    assert when.starts.day == 22


@pytest.mark.parametrize(
    ("start", "end"),
    [("15:00", "14:00"), ("22:00", "13:00"), ("18:00", "07:00"), ("23:30", "23:30"),
     ("17:59", "01:00")],
)  # fmt: skip
def test_a_mistake_is_still_refused(start: str, end: str) -> None:
    with pytest.raises(ToolFailed, match="comes before the start"):
        parse_when("2026-12-22", start, end, DAY, TZ)
