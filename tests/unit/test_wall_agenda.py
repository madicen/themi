"""WL12: the phone's Today lists today's events top to bottom from the timeline's own blocks
(so a private one is "Busy" there too), everyone's together, with the now line after the
ones already started."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from themi_home.wall_view import Block, TimelineRow, TodayLine

LA = ZoneInfo("America/Los_Angeles")


def block(title: str, when: str, x: float, past: bool = False) -> Block:
    return Block(title=title, when=when, x=x, width=5, lane=0, lanes=1, past=past)


def line(now: float) -> TodayLine:
    return TodayLine(
        start=datetime(2026, 10, 21, 7, tzinfo=LA),
        end=datetime(2026, 10, 21, 23, tzinfo=LA),
        ticks=(),
        rows=(
            TimelineRow(
                "m1",
                "Erin",
                "p1",
                (
                    block("Book club", "1:30\u20133 pm", 40.6, past=True),
                    block("Busy", "8\u20139 pm", 81.3),
                ),
            ),
            TimelineRow(
                "m2",
                "Husband",
                "p0",
                (
                    block("Lunch", "noon\u20131:30 pm", 31.3, past=True),
                    block("Gym", "5\u20136 pm", 62.5, past=True),
                ),
            ),
            TimelineRow(
                "family",
                "Family",
                "family",
                (block("Violin", "3:15\u20134:15 pm", 51.6, past=True),),
            ),
        ),
        all_day=(),
        now=now,  # 79.2 is 7:40 pm
        tomorrow=(),
    )


def test_the_agenda_is_everyones_events_in_order() -> None:
    agenda = line(79.2).agenda
    assert [(a.when, a.title, a.name) for a in agenda] == [
        ("noon\u20131:30 pm", "Lunch", "Husband"),
        ("1:30\u20133 pm", "Book club", "Erin"),
        ("3:15\u20134:15 pm", "Violin", "Family"),
        ("5\u20136 pm", "Gym", "Husband"),
        ("8\u20139 pm", "Busy", "Erin"),  # private: as the timeline shows it
    ]
    assert [a.tone for a in agenda] == ["p0", "p1", "family", "p0", "p1"]
    assert [a.past for a in agenda] == [True, True, True, True, False]


def test_the_now_line_comes_after_whats_started() -> None:
    assert line(79.2).now_after == 4  # before Busy at 8
    assert line(85.0).now_after == 5  # after everything
    assert line(10.0).now_after == 4  # the past ones still count, whatever the line says
