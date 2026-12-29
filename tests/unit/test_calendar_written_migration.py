"""IN6a: `calendar_written`, filled from the three tables that knew Themi's events before it."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.unit.test_connections_migration import counts, full_at
from themi.standard.calendar_modules import CalendarsModule
from themi.storage import migrations
from themi.storage.db import Database

CORE = 237


@pytest.fixture
def full(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Database:
    folder = CalendarsModule.migrations
    assert isinstance(folder, Path)
    db = full_at(CORE, tmp_path, monkeypatch, without=folder)
    for number, event, source, gone in (
        (40, "themi0e40", "chat", None),
        (41, "themi0e41", "task-block:7", None),
        (42, "themi0e42", "email:3", "2026-10-02"),
        (43, "", "chat", None),
    ):
        db.execute(
            "INSERT INTO themi_events (id, member_id, account_id, calendar_id, event_id, title, "
            "starts_at, ends_at, source, created_at, deleted_at) "
            "VALUES (?, 1, 1, 'primary', ?, 'x', '2026', '2026', ?, '2026-10-01', ?)",
            (number, event, source, gone),
        )
    for number, state, account in ((12, "synced", 1), (13, "approved", None), (14, "deleted", 1)):
        db.execute(
            "INSERT INTO calendar_events (source, source_id, event_id, account_id, state, "
            "created_at) VALUES ('task', ?, ?, ?, ?, '2026-10-01')",
            (number, f"themi0t{number}", account, state),
        )
    db.execute(
        "INSERT INTO calendar_copies (rule_id, source_event_id, account_id, calendar_id, "
        "event_id, starts_at) VALUES (1, 'work1', 1, 'family', 'themi0c5', '2026')"
    )
    return db


def test_every_event_themi_made_is_in_it(full: Database) -> None:
    before = counts(full)
    assert CalendarsModule.migrations is not None
    migrations.apply_track(full, "calendars", CalendarsModule.migrations)
    after = counts(full)
    before["action_categories"] += 1  # IN15: moving a calendar's events, by 0003
    assert {t: after[t] for t in before} == before
    rows = full.query("SELECT * FROM calendar_written WHERE key LIKE 'themi0%' ORDER BY key")
    assert [(r["event_id"], r["what_for"], r["state"], r["account_id"]) for r in rows] == [
        ("themi0c5", "copy:work1", "on", 1),
        ("themi0e40", "event:40", "on", 1),
        ("themi0e41", "task-block:7", "on", 1),
        ("themi0e42", "event:42", "gone", 1),
        ("themi0t12", "task:12", "on", 1),
        ("themi0t13", "task:13", "waiting", None),
        ("themi0t14", "task:14", "gone", 1),
    ]
    assert all(r["key"] == r["event_id"] for r in rows)
    assert rows[0]["uid"] == "themi0c5@google.com"
    assert not full.query("SELECT 1 FROM calendar_written WHERE key = ''")


def test_a_themi_without_calendars_has_no_such_table(tmp_path: Path) -> None:
    db = Database(tmp_path / "small.db")
    migrations.apply(db)
    assert not db.query("SELECT 1 FROM sqlite_master WHERE name = 'calendar_written'")
