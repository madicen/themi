"""KB16: a baby's day and week as pictures, for each way of feeding. Golden SVGs in
`tests/golden/pictures/`."""

from __future__ import annotations

from datetime import timedelta

import pytest

from tests.fixtures.family import SeededFamily
from tests.unit.test_baby_stats import SUNDAY, a_week, moment, week_of
from tests.unit.test_day_card import golden
from themi.drawing.render import to_png
from themi.drawing.text import text_width
from themi_home.baby_pictures import AVERAGE_X, RIGHT, day_svg, day_text, week_svg, week_text


@pytest.mark.parametrize(
    ("name", "feed"),
    [
        ("bottles", {"amount": "4.5oz"}),
        ("ml", {"amount": "120ml"}),
        ("nursing", {"side": "left"}),
        ("both", {"side": "both"}),
    ],
)
def test_the_pictures_match_their_golden_files(
    family: SeededFamily, name: str, feed: dict[str, str]
) -> None:
    logs, child, stats = a_week(family, feed=feed)
    if name == "both":  # a bottle at bedtime too, a morning away, and what a visit asks about
        for back in range(6, 0, -1):
            bedtime = moment(SUNDAY - timedelta(days=back), 19, 10)
            logs.log(child, "feed", {"amount": "3oz"}, at=bedtime)
        logs.log(child, "feed", {"amount": "3oz"}, at=moment(SUNDAY, 14))
        logs.log(child, "away", {"place": "grandparents'"}, at=moment(SUNDAY, 8))
        logs.log(child, "home", {"slept": "40"}, at=moment(SUNDAY, 10, 30))
        logs.log(child, "dose", {"medicine": "Vitamin D"}, at=moment(SUNDAY, 9))
        logs.log(child, "growth", {"weight": "14 lb 2 oz"}, at=moment(SUNDAY, 9))
    week = week_of(logs, child, stats)
    day, whole = day_svg(week, week.days[-1]), week_svg(week)
    golden(f"baby_day_{name}", day)
    golden(f"baby_week_{name}", whole)
    if name == "both":
        golden("baby_day_dark", day_svg(week, week.days[-1], "dark"))
        golden("baby_week_dark", week_svg(week, "dark"))
    for svg in (day, whole):
        assert to_png(svg, 1080)[:4] == b"\x89PNG"
        assert "Allie" in svg
    if name == "nursing":
        assert "oz" not in whole and "oz" not in day


def test_the_widest_numbers_have_room() -> None:
    average = AVERAGE_X + text_width("12 hr 55 min", 14, bold=True)
    assert average < RIGHT - text_width("10 hr 55 min to 12 hr 55 min", 12)


def test_the_words_have_the_same_numbers(family: SeededFamily) -> None:
    logs, child, stats = a_week(family)
    week = week_of(logs, child, stats)
    assert day_text(week, week.days[-1]) == (
        "Allie's Sunday so far: Slept 7 hr. Fed 4 times, 16oz in all. 3 diapers, 1 dirty."
    )
    said = week_text(week).splitlines()
    assert said[0] == "Allie's week, December 7 to 13, 2026. Averages over the last 6 full days."
    assert said[1] == "- Milk in a day: 20oz on average (the same every time)."
    chat = stats.for_chat(logs.store.get_child(child), 7)
    assert all(week.stat_words(s) in chat for s in week.stats)
    assert "Longest sleep 5 hr 30 min." in chat and "Longest between feeds 6 hr 15 min." in chat


def test_nothing_logged_still_draws(family: SeededFamily) -> None:
    logs, child, stats = a_week(family)
    logs.db.execute("DELETE FROM child_logs")
    week = week_of(logs, child, stats)
    assert "Nothing is logged for this day." in day_svg(week, week.days[-1])
    assert "Averages come after 3 full days of logs." in week_svg(week)
