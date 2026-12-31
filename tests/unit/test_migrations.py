from pathlib import Path

import pytest

from themi.storage import migrations, open_database
from themi.storage.db import Database
from themi.storage.migrations import (
    DatabaseTooNewError,
    Migration,
    MigrationError,
    apply,
    current_version,
    discover,
    split_statements,
)


def write(folder: Path, name: str, sql: str) -> None:
    (folder / name).write_text(sql)


def table_names(db: Database) -> set[str]:
    return {r["name"] for r in db.query("SELECT name FROM sqlite_master WHERE type = 'table'")}


def test_discover_orders_by_version(tmp_path: Path) -> None:
    write(tmp_path, "0002_second.sql", "CREATE TABLE b (x);")
    write(tmp_path, "0001_first.sql", "CREATE TABLE a (x);")
    write(tmp_path, "README.md", "not a migration")
    assert [(m.version, m.name) for m in discover(tmp_path)] == [(1, "first"), (2, "second")]


def test_discover_rejects_gaps_and_bad_names(tmp_path: Path) -> None:
    write(tmp_path, "0001_first.sql", "")
    write(tmp_path, "0003_third.sql", "")
    with pytest.raises(MigrationError, match="without gaps"):
        discover(tmp_path)
    (tmp_path / "0003_third.sql").unlink()
    write(tmp_path, "2_Bad-Name.sql", "")
    with pytest.raises(MigrationError, match="bad migration filename"):
        discover(tmp_path)


def test_apply_runs_in_order_and_is_idempotent(tmp_path: Path) -> None:
    write(tmp_path, "0001_first.sql", "CREATE TABLE a (x);\nINSERT INTO a VALUES (1);")
    write(tmp_path, "0002_second.sql", "CREATE TABLE b (x REFERENCES a(x));")
    db = Database(":memory:")
    assert apply(db, discover(tmp_path)) == [1, 2]
    assert apply(db, discover(tmp_path)) == []
    assert current_version(db) == 2
    assert {"a", "b", "schema_version"} <= table_names(db)


def test_apply_only_runs_new_migrations(tmp_path: Path) -> None:
    write(tmp_path, "0001_first.sql", "CREATE TABLE a (x);")
    db = Database(":memory:")
    apply(db, discover(tmp_path))
    write(tmp_path, "0002_second.sql", "CREATE TABLE b (x);")
    assert apply(db, discover(tmp_path)) == [2]


def test_failed_migration_rolls_back_entirely(tmp_path: Path) -> None:
    write(tmp_path, "0001_first.sql", "CREATE TABLE a (x);")
    write(tmp_path, "0002_broken.sql", "CREATE TABLE b (x);\nINSERT INTO missing VALUES (1);")
    db = Database(":memory:")
    with pytest.raises(MigrationError, match="0002_broken"):
        apply(db, discover(tmp_path))
    assert current_version(db) == 1
    assert "b" not in table_names(db)


def test_newer_database_is_refused(tmp_path: Path) -> None:
    write(tmp_path, "0001_first.sql", "CREATE TABLE a (x);")
    db = Database(":memory:")
    apply(db, discover(tmp_path))
    db.execute(  # CR6: the table has a track column now, so the columns are named
        "INSERT INTO schema_version (version, name, applied_at) "
        "VALUES (7, 'from_the_future', '2027-01-01')"
    )
    with pytest.raises(DatabaseTooNewError, match="schema version 7"):
        apply(db, discover(tmp_path))


def test_split_statements_keeps_trigger_bodies_whole() -> None:
    script = """
    -- a comment
    CREATE TABLE a (x);
    CREATE TRIGGER t AFTER INSERT ON a BEGIN
        UPDATE a SET x = x + 1;
        DELETE FROM a WHERE x > 10;
    END;
    INSERT INTO a VALUES (1);
    """
    statements = split_statements(script)
    assert len(statements) == 3
    assert statements[1].startswith("CREATE TRIGGER") and statements[1].endswith("END;")


def test_split_statements_rejects_unterminated_statement() -> None:
    with pytest.raises(MigrationError, match="incomplete"):
        split_statements("CREATE TABLE a (x)")


def test_bundled_migrations_apply_cleanly() -> None:
    bundled = discover()
    assert bundled and bundled[0] == Migration(1, "foundation", bundled[0].sql)
    db = open_database(":memory:")
    assert migrations.current_version(db) == bundled[-1].version
    assert {"meta", "app_secrets"} <= table_names(db)


def test_a_personal_grant_stays_only_with_whoever_made_it() -> None:
    # F16a (bug #58): a member category made automatic household-wide by one person's rule
    # becomes automatic for that person alone, and the rule becomes theirs.
    db = Database(":memory:")
    known = discover()
    apply(db, [m for m in known if m.version < 67])
    now = "2026-10-27T17:54:33+00:00"
    for member_id, name in ((1, "Erin"), (2, "Michael")):
        db.execute(
            "INSERT INTO members (id, name, role, created_at, updated_at) "
            "VALUES (?, ?, 'admin', ?, ?)",
            (member_id, name, now, now),
        )
    db.execute(
        "INSERT INTO rules (id, summary, text, kind, category, status, proposed_by, affects, "
        "created_at, updated_at) VALUES (17, 'Automatic: Archive noise emails', 'x', "
        "'autonomy_grant', 'email_archive_noise', 'locked', 2, 2, ?, ?)",
        (now, now),
    )
    db.execute(
        "UPDATE action_categories SET tier = 2, granted_by_rule = 17 "
        "WHERE name IN ('email_archive_noise', 'grocery_list_add')"
    )
    apply(db, known)
    assert db.query("SELECT category, member_id, granted_by_rule FROM member_tiers") == [
        {"category": "email_archive_noise", "member_id": 2, "granted_by_rule": 17}
    ]
    tiers = {r["name"]: r["tier"] for r in db.query("SELECT name, tier FROM action_categories")}
    assert tiers["email_archive_noise"] == 1 and tiers["grocery_list_add"] == 2
    assert db.scalar("SELECT scope FROM rules WHERE id = 17") == "personal"


def test_existing_medicine_tasks_are_marked() -> None:
    # Rx1: the live tasks "Mimi pill - 1 tab" and "Britney flea meds" become medicines.
    db = Database(":memory:")
    known = discover()
    apply(db, [m for m in known if m.version < 69])
    now = "2026-10-28T00:00:00+00:00"
    db.execute(
        "INSERT INTO members (id, name, role, created_at, updated_at) "
        "VALUES (1, 'Erin', 'admin', ?, ?)",
        (now, now),
    )
    for title in ("Mimi pill - 1 tab", "Britney flea meds", "Clean the bird cage", "Tabletop"):
        db.execute(
            "INSERT INTO tasks (title, kind, effort, created_by, default_owner, assignee, "
            "assign_reason, created_at) VALUES (?, 'physical', 1, 1, 1, 1, '', ?)",
            (title, now),
        )
    apply(db, known)
    rows = db.query("SELECT title FROM tasks WHERE medicine = 1 ORDER BY id")
    assert [r["title"] for r in rows] == ["Mimi pill - 1 tab", "Britney flea meds"]


def test_members_embed_on_the_gemini_backends_of_their_conversation_chain() -> None:
    # P7b: an embedding route for everyone who has Gemini; Claude has no embeddings API.
    db = Database(":memory:")
    known = discover()
    apply(db, [m for m in known if m.version < 73])
    now = "2026-10-30T00:00:00+00:00"
    for member_id, name in ((1, "Erin"), (2, "Husband")):
        db.execute(
            "INSERT INTO members (id, name, role, created_at, updated_at) "
            "VALUES (?, ?, 'admin', ?, ?)",
            (member_id, name, now, now),
        )
    for backend_id, member_id, kind in ((1, 1, "anthropic"), (2, 1, "gemini"), (3, 2, "anthropic")):
        db.execute(
            "INSERT INTO ai_backends (id, member_id, label, kind, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (backend_id, member_id, f"b{backend_id}", kind, now, now),
        )
    for member_id, position, backend_id in ((1, 0, 1), (1, 1, 2), (2, 0, 3)):
        db.execute(
            "INSERT INTO ai_routes (member_id, task, position, backend_id) "
            "VALUES (?, 'conversation', ?, ?)",
            (member_id, position, backend_id),
        )
    apply(db, known)
    rows = db.query("SELECT member_id, backend_id, model FROM ai_routes WHERE task = 'embedding'")
    assert rows == [{"member_id": 1, "backend_id": 2, "model": "gemini-embedding-2"}]
    assert db.scalar("SELECT COUNT(*) FROM ai_routes WHERE task = 'conversation'") == 3


def test_allowing_roborock_keeps_what_points_at_the_devices() -> None:
    # V1 rebuilds `devices`; with foreign keys on, that would cascade-delete the appliances'
    # states and cycles and orphan the laundry's loads. They're kept aside and put back.
    db = Database(":memory:")
    known = discover()
    apply(db, [m for m in known if m.version < 93])
    now = "2026-10-31T17:00:00+00:00"
    db.execute(
        "INSERT INTO devices (id, provider, external_id, name, appliance, created_at) "
        "VALUES (4, 'lg_thinq', 'lg-washer-1', 'Washer', 'washer', ?)",
        (now,),
    )
    db.execute("INSERT INTO device_states VALUES (4, 'RUNNING', ?)", (now,))
    db.execute("INSERT INTO appliance_cycles VALUES (7, 4, ?, NULL)", (now,))
    db.execute(
        "INSERT INTO laundry_loads (id, washer_id, finished_at, status) VALUES (2, 4, ?, 'wet')",
        (now,),
    )
    apply(db, known)
    assert db.query("SELECT device_id, state FROM device_states") == [
        {"device_id": 4, "state": "RUNNING"}
    ]
    assert db.scalar("SELECT device_id FROM appliance_cycles WHERE id = 7") == 4
    assert db.scalar("SELECT washer_id FROM laundry_loads WHERE id = 2") == 4
    db.execute(
        "INSERT INTO devices (provider, external_id, name, appliance, created_at) "
        "VALUES ('roborock', 'rr-1', 'Robbie', 'vacuum', ?)",
        (now,),
    )
    assert db.scalar("PRAGMA foreign_key_check") is None


def test_worn_vacuum_parts_nobody_was_told_about_are_told_at_the_next_read() -> None:
    # F115: ones worn at the first read were kept as the starting point, with no chore made.
    db = Database(":memory:")
    known = discover()
    apply(db, [m for m in known if m.version < 245])
    now = "2026-12-31T17:00:00+00:00"
    db.execute(
        "INSERT INTO devices (id, provider, external_id, name, appliance, created_at) "
        "VALUES (5, 'roborock', 'rr-1', 'Robbie', 'vacuum', ?)",
        (now,),
    )
    db.execute(
        "INSERT INTO vacuum_states VALUES (5, '{}', ?, 1, ?)",
        ('{"filter_work_time": "filter", "sensor_dirty_time": "sensors"}', now),
    )
    db.execute(
        "INSERT INTO vacuum_problems (device_id, problem, detail, status, opened_at) "
        "VALUES (5, 'part:filter', 'filter', 'open', ?)",
        (now,),
    )
    apply(db, known)
    assert db.scalar("SELECT parts FROM vacuum_states") == '{"filter_work_time":"filter"}'


def test_chat_and_sidecar_routes_start_from_what_members_use_now() -> None:
    # CM1a: chat copies each member's conversation chain, the sidecar their quick-jobs one.
    db = Database(":memory:")
    known = discover()
    apply(db, [m for m in known if m.version < 109])
    now = "2026-11-05T00:00:00+00:00"
    db.execute(
        "INSERT INTO members (id, name, role, created_at, updated_at) "
        "VALUES (1, 'Erin', 'admin', ?, ?)",
        (now, now),
    )
    for backend_id in (1, 2):
        db.execute(
            "INSERT INTO ai_backends (id, member_id, label, kind, created_at, updated_at) "
            "VALUES (?, 1, ?, 'gemini', ?, ?)",
            (backend_id, f"b{backend_id}", now, now),
        )
    for task, position, backend_id, model in (
        ("conversation", 0, 1, None),
        ("conversation", 1, 2, "fast"),
        ("structured_misc", 0, 2, None),
    ):
        db.execute(
            "INSERT INTO ai_routes (member_id, task, position, backend_id, model) "
            "VALUES (1, ?, ?, ?, ?)",
            (task, position, backend_id, model),
        )
    apply(db, [m for m in known if m.version < 148])  # CR7c's 0148 drops conversation_mode
    route = "SELECT position, backend_id, model FROM ai_routes WHERE task = ? ORDER BY position"
    assert db.query(route, ("chat",)) == db.query(route, ("conversation",))
    assert db.query(route, ("sidecar",)) == [{"position": 0, "backend_id": 2, "model": None}]
    assert db.scalar("SELECT conversation_mode FROM members WHERE id = 1") == 0


def test_0113_drops_map_answers_for_phrases_with_no_street_number() -> None:
    """F29e (bug #154): "parent's house" was cached as a place near Oroville."""
    db = Database(":memory:")
    every = discover()
    apply(db, [m for m in every if m.version < 113])
    for key in ("parent s house", "parents house", "790 la para ave palo alto ca 94306 usa"):
        db.execute(
            "INSERT INTO geocodes (query_key, lat, lon, found, fetched_at) "
            "VALUES (?, 1, 1, 1, '2026-11-05T00:00:00+00:00')",
            (key,),
        )
    apply(db, every)
    rows = db.query("SELECT query_key FROM geocodes")
    assert [r["query_key"] for r in rows] == ["790 la para ave palo alto ca 94306 usa"]


def test_0114_items_start_at_the_top_level() -> None:
    """F29g: existing list items have no parent; members see dashes."""
    db = Database(":memory:")
    every = discover()
    apply(db, [m for m in every if m.version < 114])
    db.execute("INSERT INTO lists (name, created_at) VALUES ('Pets', '2026-11-05T00:00:00+00:00')")
    db.execute(
        "INSERT INTO list_items (list_id, name, added_at) "
        "VALUES (1, 'cats', '2026-11-05T00:00:00+00:00')"
    )
    apply(db, every)
    assert db.scalar("SELECT parent_id FROM list_items") is None


def test_the_test_template_matches_a_fresh_migration() -> None:
    """Fixtures copy one migrated template (tests/fixtures/db.py); it must be the real schema:
    the core's, and every module's (AR1a)."""
    from tests.fixtures.db import core_db, migrated_db
    from themi.config import available_modules
    from themi.migration import ownership

    schema = "SELECT type, name, sql FROM sqlite_master ORDER BY type, name"
    versions = "SELECT track, MAX(version) AS v FROM schema_version GROUP BY track ORDER BY track"
    core, fresh = core_db(), open_database(":memory:")
    assert core.query(schema) == fresh.query(schema)
    assert core.query(versions) == [{"track": "core", "v": migrations.latest_version()}]
    ownership.build(fresh, available_modules().values())
    every = migrated_db()
    assert every.query(schema) == fresh.query(schema)
    assert every.query(versions) == fresh.query(versions)
    assert every.scalar("PRAGMA foreign_keys") == core.scalar("PRAGMA foreign_keys") == 1


def test_0134_keeps_every_route_while_ai_backends_is_rebuilt(tmp_path: Path) -> None:
    """Cloudflare as a backend kind: ai_backends is rebuilt, and dropping it would cascade
    to ai_routes, so the routes must come back exactly."""
    db = Database(tmp_path / "t.db")
    apply(db, [m for m in discover() if m.version < 134])
    now = "2026-11-06T00:00:00+00:00"
    db.execute("INSERT INTO family (id, name, timezone, created_at, updated_at) "
               "VALUES (1, 'F', 'UTC', ?, ?)", (now, now))  # fmt: skip
    member = db.execute(
        "INSERT INTO members (name, role, quiet_start, quiet_end, daily_limit, tracking, "
        "created_at, updated_at) VALUES ('Erin', 'admin', '22:00', '07:00', 8, '{}', ?, ?)",
        (now, now),
    )
    backend = db.execute(
        "INSERT INTO ai_backends (member_id, label, kind, created_at, updated_at) "
        "VALUES (?, 'Gemini', 'gemini', ?, ?)",
        (member, now, now),
    )
    db.execute("INSERT INTO ai_routes (member_id, task, position, backend_id, model) "
               "VALUES (?, 'step_image', 0, ?, 'm')", (member, backend))  # fmt: skip
    before = db.query("SELECT * FROM ai_routes ORDER BY task")
    apply(db)
    assert db.query("SELECT * FROM ai_routes ORDER BY task") == before
    db.execute(
        "INSERT INTO ai_backends (member_id, label, kind, created_at, updated_at) "
        "VALUES (?, 'Cloudflare', 'cloudflare', ?, ?)",
        (member, now, now),
    )
    assert "ai_routes_keep" not in table_names(db)
    assert db.query("PRAGMA foreign_key_check") == []
