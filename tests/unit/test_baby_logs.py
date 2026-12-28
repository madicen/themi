"""KB1: the baby's logs: times from words, what a log says, encrypted details, summaries."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from tests.fixtures.family import SeededFamily, adults
from themi import clock
from themi_home.baby import KINDS, BabyLogs, clock_words, length_words, what_words, when_from_words
from themi_home.baby_away import hours_in, spans, told_from, told_words
from themi_home.baby_nights import BabyShifts
from themi_home.baby_stats import BabyStats
from themi_home.baby_wall import picked_time, time_pick

PACIFIC = ZoneInfo("America/Los_Angeles")
NOW = datetime(2026, 12, 13, 15, 30, tzinfo=PACIFIC)  # a Sunday afternoon


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        ("", NOW),
        ("now", NOW),
        ("just now", NOW),
        ("20 minutes ago", NOW - timedelta(minutes=20)),
        ("an hour ago", NOW - timedelta(hours=1)),
        ("half an hour ago", NOW - timedelta(minutes=30)),
        ("2 hrs ago", NOW - timedelta(hours=2)),
        ("3:10", datetime(2026, 12, 13, 15, 10, tzinfo=PACIFIC)),
        ("at 3", datetime(2026, 12, 13, 15, 0, tzinfo=PACIFIC)),
        ("3:45", datetime(2026, 12, 13, 3, 45, tzinfo=PACIFIC)),  # 3:45pm is still to come
        ("11pm", datetime(2026, 12, 12, 23, 0, tzinfo=PACIFIC)),
        ("9:15am", datetime(2026, 12, 13, 9, 15, tzinfo=PACIFIC)),
        ("14:05", datetime(2026, 12, 13, 14, 5, tzinfo=PACIFIC)),
    ],
)
def test_times_from_words(words: str, expected: datetime) -> None:
    assert when_from_words(words, NOW, PACIFIC) == expected


@pytest.mark.parametrize("words", ["tomorrow", "25:00", "13pm", "after lunch"])
def test_words_it_cant_place(words: str) -> None:
    with pytest.raises(ValueError):
        when_from_words(words, NOW, PACIFIC)


def test_clock_and_length_words() -> None:
    assert clock_words(NOW - timedelta(minutes=20), NOW, PACIFIC) == "3:10"
    assert clock_words(NOW - timedelta(hours=16), NOW, PACIFIC) == "yesterday at 11:30"
    assert length_words(timedelta(minutes=80)) == "1 hour 20 minutes"
    assert length_words(timedelta(hours=3)) == "3 hours"
    assert length_words(timedelta(minutes=1)) == "1 minute"


@pytest.mark.parametrize(
    ("kind", "details", "said"),
    [
        ("feed", {"amount": "4oz"}, "4oz"),
        ("feed", {"amount": "4oz", "side": "left"}, "4oz, left side"),
        ("feed", {}, "a feed"),
        ("sleep", {}, "down"),
        ("wake", {}, "up"),
        ("diaper", {"diaper": "wet"}, "wet diaper"),
        ("diaper", {"diaper": "both"}, "wet and dirty diaper"),
        ("dose", {"medicine": "Tylenol", "dose": "2.5ml"}, "Tylenol 2.5ml"),
        ("growth", {"weight": "12 lb 4 oz", "length": "23 in"}, "12 lb 4 oz, 23 in"),
        ("note", {"text": "a bit fussy"}, "a bit fussy"),
    ],
)
def test_each_kind_says_what_it_is(kind: str, details: dict[str, str], said: str) -> None:
    assert kind in KINDS
    assert what_words(kind, details) == said


def logs_for(family: SeededFamily) -> tuple[BabyLogs, int]:
    from themi.core.services import Services
    from themi.modules.context import apply_track
    from themi_home.baby import BabyModule

    assert BabyModule.migrations is not None
    apply_track(family.store.db, BabyModule.name, BabyModule.migrations)
    services = Services.__new__(Services)
    services.store = family.store  # only the store is read here
    allie = family.store.create_child(
        family.erin,
        "Alex",
        date(2026, 8, 14),
        nickname="Allie",
        pronouns="she",
        guardians=adults(family.store),
    )
    return BabyLogs(services), allie.id


def test_the_details_are_encrypted(frozen_clock: datetime, family: SeededFamily) -> None:
    logs, allie = logs_for(family)
    logs.log(allie, "dose", {"medicine": "Tylenol", "dose": "2.5ml"}, by=family.erin)
    raw = family.store.db.one("SELECT * FROM child_logs")
    assert raw is not None
    assert b"Tylenol" not in bytes(raw["details"]) and raw["kind"] == "dose"
    last = logs.last(allie, "dose")
    assert last is not None and last.details == {"medicine": "Tylenol", "dose": "2.5ml"}
    assert last.by_name == "Erin" and last.logged_by == family.erin.id


def test_a_week_is_a_summary_not_rows(family: SeededFamily) -> None:
    clock.freeze(datetime(2026, 12, 12, 20, 0, tzinfo=PACIFIC))
    logs, allie = logs_for(family)
    for at, kind in [
        ((12, 20, 0), "sleep"),
        ((13, 1, 0), "wake"),  # a night waking
        ((13, 1, 20), "feed"),
        ((13, 1, 40), "sleep"),
        ((13, 6, 40), "wake"),
    ]:
        logs.log(allie, kind, {"amount": "4oz"} if kind == "feed" else {},
                 at=datetime(2026, 12, *at, tzinfo=PACIFIC))  # fmt: skip
    clock.freeze(datetime(2026, 12, 13, 9, 0, tzinfo=PACIFIC))
    stats = BabyStats(logs, BabyShifts(logs.services, logs))
    summary = stats.for_chat(logs.store.get_child(allie), 2)
    assert summary.splitlines()[1] == (
        "Sun Dec 13, so far: Slept 6 hr. Fed once, 4oz in all. Longest sleep 5 hr. "
        "Woke once between 10 pm and 6 am."
    )
    assert "1:20" not in summary


def test_kb11_the_last_dirty_diaper_and_how_she_was_then(family: SeededFamily) -> None:
    clock.freeze(NOW)
    logs, allie = logs_for(family)
    assert logs.last_dirty(allie) is None
    for hours, diaper in ((30, "dirty"), (26, "both"), (3, "wet"), (1, "")):
        logs.log(allie, "diaper", {"diaper": diaper}, at=NOW - timedelta(hours=hours))
    found = logs.last_dirty(allie)
    assert found is not None and found.at == NOW - timedelta(hours=26)
    before = logs.last_dirty(allie, NOW - timedelta(hours=27))
    assert before is not None and before.at == NOW - timedelta(hours=30)
    logs.log(allie, "wake", at=NOW - timedelta(hours=4))
    logs.log(allie, "sleep", at=NOW - timedelta(minutes=30))
    assert (logs.sleep_kind(allie), logs.sleep_kind(allie, NOW - timedelta(hours=2))) == (
        "wake",
        "sleep",
    )
    assert logs.already(allie, "sleep") is not None
    assert logs.already(allie, "sleep", NOW - timedelta(hours=2)) is None


def test_kb11_a_picked_time_is_within_the_last_day() -> None:
    assert picked_time("", NOW) is None
    assert picked_time((NOW - timedelta(hours=24)).isoformat(), NOW) == NOW - timedelta(hours=24)
    for wrong in (NOW + timedelta(minutes=1), NOW - timedelta(hours=25), NOW.replace(tzinfo=None)):
        with pytest.raises(ValueError):
            picked_time(wrong.isoformat(), NOW)
    pick = time_pick(NOW - timedelta(hours=1), NOW, PACIFIC)
    assert (pick.words, pick.ago) == ("2:30 pm", "1 hr ago")
    assert [on for _, _, on in pick.jumps] == [False, False, True, False]
    # five minutes later than two minutes ago is now, and it stops a day back
    assert time_pick(NOW - timedelta(minutes=2), NOW, PACIFIC).later == ""
    oldest = time_pick(NOW - timedelta(hours=24), NOW, PACIFIC)
    assert oldest.earlier == oldest.at


# ----- KB13: baths, and time away -----------------------------------------------------------


def run_sql(family: SeededFamily, path: Path) -> None:
    for statement in path.read_text().split(";\n"):
        if statement.strip():
            family.store.db.execute(statement)


def test_kb13_the_migration_keeps_every_log(family: SeededFamily) -> None:
    from themi_home.baby import BabyModule

    path = Path(str(BabyModule.migrations))
    logs, allie = logs_for(family)
    db = family.store.db
    # back to the table as it was before 0007, with a log in it
    db.execute("DROP TABLE child_logs")
    run_sql(family, path / "0001_child_logs.sql")
    logs.log(allie, "feed", {"amount": "4oz"}, at=NOW - timedelta(hours=1), by=family.erin)
    logs.log(allie, "note", {"text": "a bit fussy"}, at=NOW - timedelta(minutes=5))
    before = db.query("SELECT * FROM child_logs ORDER BY id")
    run_sql(family, path / "0007_baths_and_away.sql")
    assert db.query("SELECT * FROM child_logs ORDER BY id") == before
    found = db.query("SELECT name FROM sqlite_master WHERE tbl_name = 'child_logs' AND sql != ''")
    assert {r["name"] for r in found} == {
        "child_logs", "child_logs_by_kind", "child_logs_by_time",
    }  # fmt: skip
    for kind in ("bath", "away", "home"):
        logs.log(allie, kind, at=NOW)


def test_kb13_hours_away_are_unknown(family: SeededFamily) -> None:
    clock.freeze(NOW)  # Sunday, 3:30 pm
    logs, allie = logs_for(family)
    h = timedelta(hours=1)
    child = logs.store.get_child(allie)
    logs.log(allie, "sleep", at=NOW - 6 * h)  # asleep as she left
    logs.log(allie, "away", {"place": "grandparents'"}, at=NOW - 5 * h)
    assert logs.asleep(allie) is None  # nobody knows
    stats = BabyStats(logs, BabyShifts(logs.services, logs))
    assert logs.asleep(allie, NOW - 5.5 * h) == (True, NOW - 6 * h)
    gone = logs.away(allie)
    assert gone is not None and gone.details == {"place": "grandparents'"}
    assert "Slept 1 hr." in stats.for_chat(child, 1)
    logs.log(allie, "home", {"slept": "90", "dirty": "1"}, at=NOW - h)
    assert logs.away(allie) is None and logs.asleep(allie) == (False, NOW - h)
    assert "Slept 1 hr." in stats.for_chat(
        logs.store.get_child(allie), 1
    )  # theirs is told, not counted
    dirty = logs.last_dirty(allie)
    assert dirty is not None and dirty.kind == "home"
    (away,) = spans(logs, allie, NOW - 3 * h, NOW - 2 * h)  # inside it
    assert (away.left, away.back, away.told) == (NOW - 5 * h, NOW - h, {"slept": 90, "dirty": 1})
    assert hours_in([away], NOW - 3 * h, NOW) == 2 * h
    assert spans(logs, allie, NOW - h / 2, NOW) == []


def test_kb13_rough_numbers_and_their_words() -> None:
    assert told_from({"slept": "90", "fed": "0", "wet": "x", "dirty": "999"}) == {"slept": 90}
    assert told_words({"slept": 90, "fed": 2, "wet": 2, "dirty": 1}) == (
        "slept about 1 hour 30 minutes, fed 2 times, 2 wet and 1 dirty diapers"
    )
    assert told_words({"fed": 1, "dirty": 1}) == "fed once, 1 dirty diaper"
    assert told_words({}) == ""
