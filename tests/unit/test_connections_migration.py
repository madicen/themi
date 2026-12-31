"""IN2: the tables of accounts and devices made again, in a database with a row in every
table. Dropping one with foreign keys on would empty the 17 or so that point at it."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from themi.config import available_modules
from themi.migration import ownership
from themi.storage import migrations
from themi.storage.db import Database
from themi.storage.migrations import Migration, MigrationError, discover

BEFORE = 234
GOOGLE = "https://www.googleapis.com/auth/"
MAIL, CALENDAR, DRIVE = f"{GOOGLE}gmail.modify", f"{GOOGLE}calendar.events", f"{GOOGLE}drive.file"
PARENTS = ("linked_accounts", "devices")


def tables(db: Database) -> list[str]:
    """Ordinary tables: not a full-text search's own."""
    rows = db.query("SELECT name, sql FROM sqlite_master WHERE type = 'table'")
    search = [r["name"] for r in rows if (r["sql"] or "").startswith("CREATE VIRTUAL")]
    return sorted(
        r["name"]
        for r in rows
        if not r["name"].startswith(("sqlite_", *search)) and r["name"] != "schema_version"
    )


def pointing_at(db: Database, parent: str) -> list[str]:
    return [
        t
        for t in tables(db)
        if any(k["table"] == parent for k in db.query(f'PRAGMA foreign_key_list("{t}")'))
    ]


def pointing_at_nothing(db: Database) -> list[tuple[str, int, str]]:
    """Sorted: SQLite gives no order for these, and it isn't the same everywhere."""
    found = db.query("PRAGMA foreign_key_check")
    return sorted((f["table"], f["rowid"], f["parent"]) for f in found)


def a_row_in_every_table(db: Database) -> None:
    """All ones: so whatever points at a row, points at one that's there."""
    db.execute("PRAGMA foreign_keys = OFF")
    db.execute("PRAGMA ignore_check_constraints = ON")
    for trigger in db.query("SELECT name FROM sqlite_master WHERE type = 'trigger'"):
        db.execute(f'DROP TRIGGER "{trigger["name"]}"')
    for table in tables(db):
        if db.scalar(f'SELECT COUNT(*) FROM "{table}"'):
            continue  # a table that comes with rows
        columns = [c["name"] for c in db.query(f'PRAGMA table_info("{table}")')]
        names = ", ".join(f'"{c}"' for c in columns)
        db.execute(f'INSERT INTO "{table}" ({names}) VALUES ({", ".join("1" for _ in columns)})')
    db.execute("PRAGMA ignore_check_constraints = OFF")
    db.execute("PRAGMA foreign_keys = ON")


def full_at(
    version: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, without: Path | None = None
) -> Database:
    """A database as the core's migrations up to `version` left it, on disk, with every
    module's tables and a row in each. `without`: a module's migrations not run yet."""

    def as_it_was(folder: Any = None) -> list[Migration]:
        if folder is None:
            return discover()[:version]
        if folder == without:
            return []
        if version >= 236:
            return discover(folder)
        # IN3a renamed a column that one module's first migration reads
        return [replace(m, sql=m.sql.replace("e.service_id", "e.gmail_id"))
                for m in discover(folder)]  # fmt: skip

    db = Database(tmp_path / "themi.db")
    with monkeypatch.context() as m:
        m.setattr(migrations, "discover", as_it_was)
        ownership.build(db, available_modules().values())
    a_row_in_every_table(db)
    return db


@pytest.fixture
def full(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Database:
    """A database from before IN2."""
    db = full_at(BEFORE, tmp_path, monkeypatch)
    db.execute("DELETE FROM linked_accounts")
    for number, address, scopes, watched, enabled in (
        (1, "erin@example.com", [MAIL, CALENDAR, DRIVE, "openid"], 1, 1),
        (2, "old@example.com", [], 0, 0),  # from before scopes were kept
        (7, "calendar@example.com", ["openid", CALENDAR], 1, 1),  # with Gmail turned off
    ):
        db.execute(
            "INSERT INTO linked_accounts (id, member_id, provider, address, refresh_token, "
            "watched, enabled, scopes, history_id, poll_failures, created_at, urgent_senders) "
            "VALUES (?, 1, 'gmail', ?, x'ab', ?, ?, ?, '4242', 3, '2026-01-01', "
            "'[\"@x.example\"]')",
            (number, address, watched, enabled, json.dumps(scopes)),
        )
    return db


def counts(db: Database) -> dict[str, int]:
    return {t: db.scalar(f'SELECT COUNT(*) FROM "{t}"') for t in tables(db)}


def test_nothing_that_points_at_an_account_or_a_device_is_lost(full: Database) -> None:
    # the accounts were made again above, so what points at them has to be put back
    a_row_in_every_table(full)
    before, children = counts(full), {p: pointing_at(full, p) for p in PARENTS}
    dangling = pointing_at_nothing(full)  # ones in a table that came with rows
    assert len(children["linked_accounts"]) >= 17 and len(children["devices"]) >= 10
    assert all(before[t] for t in before)

    assert migrations.apply(full)[0] == BEFORE + 1
    after = counts(full)
    after["google_task_inbox"] = after["voice_inbox"]  # IN18: its name since
    after["action_categories"] -= 1  # F115 adds one, vacuum_part
    assert {t: after[t] for t in before} == before
    assert {p: pointing_at(full, p) for p in PARENTS} == {
        # IN14's migration comes after, and points at accounts too
        "linked_accounts": sorted(
            [
                *(c for c in children["linked_accounts"] if c != "google_task_inbox"),
                "voice_inbox",
                "account_uses",
                "account_moves",
            ]
        ),
        "devices": sorted([*children["devices"], "device_sources"]),  # IN16c
    }
    assert pointing_at_nothing(full) == dangling
    assert full.scalar("PRAGMA foreign_keys") == 1  # on again
    full.execute("UPDATE voice_inbox SET account_id = 7")
    full.execute("DELETE FROM linked_accounts WHERE id = 7")  # unlinking still forgets
    assert full.scalar("SELECT COUNT(*) FROM voice_inbox") == 0
    assert full.scalar("SELECT COUNT(*) FROM account_uses WHERE account_id = 7") == 0


def test_accounts_keep_their_ids_and_get_the_uses_they_already_allowed(full: Database) -> None:
    migrations.apply(full)
    rows = full.query("SELECT * FROM linked_accounts ORDER BY id")
    assert [r["id"] for r in rows] == [1, 2, 7]
    assert {r["provider"] for r in rows} == {"google"} and {r["kind"] for r in rows} == {"oauth"}
    assert [r["enabled"] for r in rows] == [1, 0, 1]
    assert all(r["refresh_token"] == b"\xab" and r["retired_at"] is None for r in rows)
    assert all(r["urgent_senders"] == '["@x.example"]' for r in rows)
    uses = full.query("SELECT account_id, use, switched_on, place, poll_failures FROM account_uses")
    assert sorted(tuple(u.values()) for u in uses) == [
        (1, "calendar", 1, None, 0),
        (1, "documents", 1, None, 0),
        (1, "mail", 1, "4242", 3),
        (2, "mail", 0, "4242", 3),
        (7, "calendar", 1, None, 0),
    ]


def test_a_copy_is_kept_from_before(full: Database) -> None:
    migrations.apply(full)
    copy = Path(f"{full.path}.before-core-0235")
    assert copy.stat().st_mode & 0o077 == 0  # only Themi's own to read
    with sqlite3.connect(copy) as old:
        assert old.execute("SELECT MAX(version) FROM schema_version WHERE track = 'core'"
                           ).fetchone() == (BEFORE,)  # fmt: skip
        assert old.execute("SELECT provider FROM linked_accounts").fetchone() == ("gmail",)
    old.close()


def test_a_new_database_has_nothing_to_copy(tmp_path: Path) -> None:
    db = Database(tmp_path / "new.db")
    migrations.apply(db)
    assert [p.name for p in tmp_path.glob("*before*")] == []


BAD = """-- themi: rebuild
CREATE TABLE toys_new (id INTEGER PRIMARY KEY, name TEXT);
INSERT INTO toys_new SELECT id, name FROM toys WHERE id = 1;
DROP TABLE toys;
ALTER TABLE toys_new RENAME TO toys;
"""


def test_a_rebuild_that_loses_a_row_something_points_at_changes_nothing(tmp_path: Path) -> None:
    first = Migration(
        1,
        "toys",
        "CREATE TABLE toys (id INTEGER PRIMARY KEY, name TEXT);\n"
        "CREATE TABLE owners (toy INTEGER REFERENCES toys(id) ON DELETE CASCADE);\n",
    )
    db = Database(tmp_path / "toys.db")
    migrations.apply(db, [first])
    for number in (1, 2):
        db.execute("INSERT INTO toys VALUES (?, 'bear')", (number,))
        db.execute("INSERT INTO owners VALUES (?)", (number,))
    with pytest.raises(MigrationError, match="point at nothing, in owners"):
        migrations.apply(db, [first, Migration(2, "smaller", BAD)])
    assert db.scalar("SELECT COUNT(*) FROM toys") == db.scalar("SELECT COUNT(*) FROM owners") == 2
    assert migrations.current_version(db) == 1 and db.scalar("PRAGMA foreign_keys") == 1
    assert (tmp_path / "toys.db.before-core-0002").exists()


def test_a_rebuild_cant_be_part_of_another_change(tmp_path: Path) -> None:
    db = Database(tmp_path / "x.db")
    with db.transaction(), pytest.raises(RuntimeError), db.rebuilding():
        pass


def test_every_migration_that_drops_a_table_others_point_at_says_so() -> None:
    """From IN2 on: the ones before it kept what pointed at the table some other way."""
    db = Database(":memory:")
    ownership.build(db, available_modules().values())
    pointed_at = {t for t in tables(db) if pointing_at(db, t)}
    for migration in discover()[BEFORE:]:
        dropped = {t for t in pointed_at if f"DROP TABLE {t};" in migration.sql}
        assert not dropped or migration.rebuilds, (migration.name, dropped)
