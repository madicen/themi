"""KB15: a baby's day and week, against weeks worked out by hand."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from tests.fixtures.family import SeededFamily
from tests.unit.test_baby_logs import NOW, PACIFIC, logs_for
from themi import clock
from themi_home.baby import BabyLogs
from themi_home.baby_nights import BabyShifts
from themi_home.baby_stats import BabyStats, Week

SUNDAY = NOW.date()  # 2026-12-13, 3:30 pm
BOTTLE = {"amount": "4oz"}


def moment(day: date, hour: int, minute: int = 0) -> datetime:
    """`hour` may be past 24: the small hours of the next day."""
    on = day + timedelta(days=hour // 24)
    return datetime(on.year, on.month, on.day, hour % 24, minute, tzinfo=PACIFIC)


def usual_day(
    logs: BabyLogs, child: int, day: date, feed: dict[str, str] | None = None,
    skip: tuple[str, ...] = (),
) -> None:  # fmt: skip
    """One of the days below, up to now: down at 7:30 pm, up 1 to 1:30, up at 6:30, a nap at
    noon: 11 hours 30 minutes in 24. Five feeds, 6 hours 15 minutes apart at most. Three wet
    diapers, one of them dirty too."""
    feed = BOTTLE if feed is None else feed
    for hour, minute, kind, details in [
        (1, 0, "wake", {}), (1, 15, "feed", feed), (1, 30, "sleep", {}), (6, 30, "wake", {}),
        (7, 0, "feed", feed), (7, 5, "diaper", {"diaper": "wet"}), (11, 0, "feed", feed),
        (11, 5, "diaper", {"diaper": "both"}), (12, 0, "sleep", {}), (13, 0, "wake", {}),
        (15, 0, "feed", feed), (15, 5, "diaper", {"diaper": "wet"}), (19, 0, "feed", feed),
        (19, 30, "sleep", {}),
    ]:  # fmt: skip
        at = moment(day, hour, minute)
        if kind not in skip and at <= clock.now():
            logs.log(child, kind, details, at=at)


def a_week(family: SeededFamily, now: datetime = NOW, **how: dict[str, str]) -> tuple[
    BabyLogs, int, BabyStats
]:  # fmt: skip
    clock.freeze(now)
    logs, child = logs_for(family)
    for back in range(8, -1, -1):
        usual_day(logs, child, now.date() - timedelta(days=back), how.get("feed"))
    return logs, child, BabyStats(logs, BabyShifts(logs.services, logs))


def week_of(logs: BabyLogs, child: int, stats: BabyStats) -> Week:
    return stats.week(logs.store.get_child(child))


def table(week: Week) -> dict[str, tuple[str, str]]:
    return {s.label: (s.average, s.span) for s in week.stats}


def test_a_week_of_bottles(family: SeededFamily) -> None:
    logs, child, stats = a_week(family)
    logs.log(child, "feed", {"amount": "6oz"}, at=moment(SUNDAY - timedelta(days=2), 17))
    week = week_of(logs, child, stats)
    assert [d.day for d in week.days] == [SUNDAY - timedelta(days=b) for b in range(6, -1, -1)]
    assert (week.fed_by, week.unit, week.full, week.left_out) == ("bottles", "oz", 6, "")
    assert table(week) == {
        "Milk in a day": ("21oz", "20oz to 26oz"),  # (5 * 20 + 26) / 6
        "Milk at each feed": ("4.1oz", "4oz to 6oz"),  # 126 / 31
        "Feeds in a day": ("5.2", "5 to 6"),
        "Longest between feeds": ("6 hr 15 min", "the same every time"),
        "Wet diapers in a day": ("3", "the same every time"),
        "Dirty diapers in a day": ("1", "the same every time"),
        "Sleep in 24 hours": ("11 hr 30 min", "the same every time"),
        "Longest sleep at night": ("5 hr 30 min", "the same every time"),
    }
    today = week.days[-1]
    assert week.day_words(today) == (
        "Slept 7 hr. Fed 4 times, 16oz in all. 3 diapers, 1 dirty."  # up to now
    )
    assert week.basis == "Averages over the last 6 full days."
    assert week.knowing == (
        "Last dirty diaper at 11:05.",
        "Allie went down for the night within 20 minutes of 7:30 every evening.",
    )


@pytest.mark.parametrize("feed", [{"side": "left"}, {"side": "both"}])
def test_nursing_never_reads_as_no_milk(family: SeededFamily, feed: dict[str, str]) -> None:
    logs, child, stats = a_week(family, feed=feed)
    week = week_of(logs, child, stats)
    found = table(week)
    assert week.fed_by == "nursing" and found["Feeds in a day"][0] == "5"
    assert not any("oz" in " ".join((k, *v)) or "Milk" in k for k, v in found.items())
    assert "Nursed 4 times." in week.day_words(week.days[-1])
    assert week.milk_words(week.days[0]) == "5 feeds"


def test_bottles_and_nursing_are_counted_apart(family: SeededFamily) -> None:
    logs, child, stats = a_week(family, feed={"side": "left"})
    for back in range(6, -1, -1):  # a bottle each day, in ml
        logs.log(child, "feed", {"amount": "90ml"}, at=moment(SUNDAY - timedelta(days=back), 9))
    logs.log(child, "feed", {"amount": "1oz"}, at=moment(SUNDAY - timedelta(days=1), 10))
    found = table(week := week_of(logs, child, stats))
    assert week.unit == "ml" and week.fed_by == "both"
    assert found["From bottles in a day"] == ("95ml", "90ml to 120ml")  # an ounce is 30ml
    assert found["At each bottle"] == ("81ml", "30ml to 90ml")
    assert found["Bottles in a day"] == ("1.2", "1 to 2")
    assert found["Nursed in a day"] == ("5", "the same every time")
    assert "Feeds in a day" not in found and "Milk in a day" not in found
    assert "1 bottle, 90ml, and nursed 4 times." in week.day_words(week.days[-1])


def test_a_bottle_nobody_said_the_amount_of_leaves_its_day_out(family: SeededFamily) -> None:
    logs, child, stats = a_week(family)
    logs.log(child, "feed", {}, at=moment(SUNDAY - timedelta(days=1), 17))
    found = table(week_of(logs, child, stats))
    assert found["Milk in a day"] == ("20oz", "the same every time")
    assert found["Feeds in a day"] == ("5.2", "5 to 6")


def test_days_left_out_and_why(family: SeededFamily) -> None:
    clock.freeze(NOW)
    logs, child = logs_for(family)
    stats = BabyStats(logs, BabyShifts(logs.services, logs))
    day = {back: SUNDAY - timedelta(days=back) for back in range(7)}
    logs.log(child, "feed", BOTTLE, at=moment(day[6], 17))  # the log begins on Monday
    for back in (5, 3, 1):
        usual_day(logs, child, day[back])
    logs.log(child, "wake", at=moment(day[4], 6, 30))
    logs.log(child, "wake", at=moment(day[2], 6, 30))
    logs.log(child, "wake", at=moment(SUNDAY, 6, 30))
    logs.log(child, "away", {"place": "daycare"}, at=moment(day[2], 9))
    logs.log(child, "feed", {"amount": "8oz"}, at=moment(day[2], 10))  # a sitter's
    logs.log(child, "home", {"slept": "60", "fed": "2"}, at=moment(day[2], 15))
    week = week_of(logs, child, stats)
    # Wednesday has its small hours only, but they're logged: full, as far as anyone knows
    assert week.left_out == ("Left out: Friday (away for part of it), Monday (only partly logged).")
    assert week.full == 4
    assert table(week)["Milk in a day"] == ("20oz", "the same every time")
    assert week.away_words(week.days[4]) == (
        "Away at daycare, from 9:00 am to 3:00 pm; those hours aren't counted. They said: "
        "slept about 1 hour, fed 2 times.",
    )
    assert week.basis == "Averages over the last 4 full days."


def test_too_few_days_have_no_averages(family: SeededFamily) -> None:
    clock.freeze(NOW)
    logs, child = logs_for(family)
    stats = BabyStats(logs, BabyShifts(logs.services, logs))
    for back in (3, 2, 1, 0):  # the first was begun at 1 am: two full days
        usual_day(logs, child, SUNDAY - timedelta(days=back))
    week = week_of(logs, child, stats)
    assert week.stats == () and week.full == 2
    assert week.basis == "Averages come after 3 full days of logs."
    assert week.day_words(week.days[0]) == "Nothing is logged for this day."


def test_what_nobody_logs_isnt_averaged_as_nothing(family: SeededFamily) -> None:
    clock.freeze(NOW)
    logs, child = logs_for(family)
    stats = BabyStats(logs, BabyShifts(logs.services, logs))
    for back in range(8, -1, -1):
        usual_day(logs, child, SUNDAY - timedelta(days=back), skip=("sleep", "wake", "diaper"))
    week = week_of(logs, child, stats)
    assert set(table(week)) == {
        "Milk in a day", "Milk at each feed", "Feeds in a day", "Longest between feeds",
    }  # fmt: skip
    assert week.day_words(week.days[0]) == "Fed 5 times, 20oz in all."


def test_a_waking_nobody_logged(family: SeededFamily) -> None:
    logs, child, stats = a_week(family)
    # Friday evening's "up" at 1 and 6:30 were never tapped, nor was Saturday's nap
    for kind, day, hour, minute in (
        ("wake", 1, 1, 0), ("sleep", 1, 1, 30), ("wake", 1, 6, 30), ("sleep", 1, 12, 0),
    ):  # fmt: skip
        at = moment(SUNDAY - timedelta(days=day), hour, minute)
        found = logs.last(child, kind, before=at)
        assert found is not None and logs.undo(child, found.key)
    week = week_of(logs, child, stats)
    assert "Saturday (only partly logged)" in week.left_out  # 17 hours isn't a sleep
    assert table(week)["Sleep in 24 hours"][1] == "the same every time"


def test_one_going_on_is_up_to_now(family: SeededFamily) -> None:
    logs, child, stats = a_week(family)
    logs.log(child, "sleep", at=NOW - timedelta(minutes=30))
    today = (week := week_of(logs, child, stats)).days[-1]
    assert today.sleeps[-1].going and "Slept 7 hr 30 min." in week.day_words(today)
    assert week.events(today)[-2][1] == "Asleep since 3:00 pm, 30 min so far"


@pytest.mark.parametrize(
    ("sunday", "hours", "slept"), [(date(2027, 3, 14), 23, 630), (date(2026, 11, 1), 25, 750)]
)
def test_the_days_the_clocks_change(
    family: SeededFamily, sunday: date, hours: int, slept: int
) -> None:
    """Down 1:30 to 6:30 by the clock: four hours in spring, six in the fall."""
    now = moment(sunday + timedelta(days=1), 15, 30)
    logs, child, stats = a_week(family, now=now)
    week = week_of(logs, child, stats)
    day = week.of(sunday)
    assert day.end - day.start == timedelta(hours=hours)
    assert round(day.slept.total_seconds() / 60) == slept
    noon = moment(sunday, 12)
    assert day.across(noon) == round(100 * (hours - 12) / hours, 2)


def test_worth_knowing_is_plain(family: SeededFamily) -> None:
    logs, child, stats = a_week(family)
    # last night she went from 7:30 to 3:30
    for hour, minute, kind in ((1, 0, "wake"), (1, 30, "sleep")):
        found = logs.last(child, kind, before=moment(SUNDAY, hour, minute))
        assert found is not None and logs.undo(child, found.key)
    logs.log(child, "wake", at=moment(SUNDAY, 3, 30))
    logs.log(child, "sleep", at=moment(SUNDAY, 4))
    # and one evening she was down at 9
    late = logs.last(child, "sleep", before=moment(SUNDAY - timedelta(days=3), 20))
    assert late is not None and logs.undo(child, late.key)
    logs.log(child, "sleep", at=moment(SUNDAY - timedelta(days=3), 21))
    assert week_of(logs, child, stats).knowing == (
        "Last dirty diaper at 11:05.",
        "Allie's longest sleep at night was 5 hr 30 min on Monday night and 8 hr on Saturday "
        "night.",
    )


def test_medicine_and_weight(family: SeededFamily) -> None:
    logs, child, stats = a_week(family)
    for back in range(6, -1, -1):
        logs.log(
            child, "dose", {"medicine": "Vitamin D"}, at=moment(SUNDAY - timedelta(days=back), 8)
        )
    logs.log(child, "dose", {"medicine": "Tylenol", "dose": "2.5ml"}, at=NOW)
    logs.log(child, "growth", {"weight": "14 lb 2 oz"}, at=moment(SUNDAY - timedelta(days=9), 10))
    logs.log(child, "growth", {"length": "25 in"}, at=NOW)
    week = week_of(logs, child, stats)
    assert week.medicine == "Medicine this week: Vitamin D 7 times, Tylenol once."
    assert week.weight == "Last weighed 14 lb 2 oz, on December 4."
