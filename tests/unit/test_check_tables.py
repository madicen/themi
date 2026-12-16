"""AR6b: a feature's table is changed by its own code, and nobody reads the outbox's."""

from __future__ import annotations

from pathlib import Path

from themi.config import available_modules
from themi.migration.ownership import CORE, WRITERS
from tools.check_tables import ALSO, ALSO_WITH, KNOWN, problems, real_homes

REPO_SRC = Path(__file__).resolve().parents[2] / "src"
HOMES = {
    "tasks": ("themi.standard.tasks",),
    "trips": ("themi_home.trip*",),
    "outbox": ("themi.channels*",),
    "members": ("themi.accounts.store",),
}
NONE: frozenset[tuple[str, str]] = frozenset()


def plant(src: Path, rel: str, text: str) -> None:
    path = src / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_the_real_code_keeps_to_it() -> None:
    assert problems(REPO_SRC, real_homes()) == []


def test_every_table_has_one_home_and_its_files_are_there() -> None:
    listed = [table for tables in WRITERS.values() for table in tables]
    assert sorted(listed) == sorted(CORE)
    extra = [home for also in (ALSO, ALSO_WITH) for homes in also.values() for home in homes]
    for home in [*WRITERS, *ALSO_WITH, *extra]:
        assert list(REPO_SRC.glob(home.replace(".", "/") + ("" if "*" in home else ".py"))), home
    assert set(ALSO) <= set(available_modules())


def test_the_known_list_only_shrinks() -> None:
    assert len(KNOWN) <= 11  # 38 on 2026-12-15, before AR8


def test_a_change_to_anothers_table_is_caught(tmp_path: Path) -> None:
    plant(
        tmp_path,
        "themi_home/feeders.py",
        'def f(db, n):\n    db.execute("UPDATE tasks SET title = ? WHERE id = ?", (n, 1))\n'
        '    db.execute(f"DELETE FROM trips WHERE id IN ({n})")\n'
        '    db.execute("INSERT OR IGNORE INTO members (id) VALUES (1)")\n'
        '    db.query("SELECT id FROM tasks")\n',
    )
    found = problems(tmp_path, HOMES, NONE)
    assert found == [
        "themi_home/feeders.py:3: changes trips, which themi_home.trip* keeps; "
        "use or add a method there",
        "themi_home/feeders.py:2: changes tasks, which themi.standard.tasks keeps; "
        "use or add a method there",
        "themi_home/feeders.py:4: changes members, which themi.accounts.store keeps; "
        "use or add a method there",
    ]


def test_its_own_files_and_an_accounts_move_may(tmp_path: Path) -> None:
    for rel in ("themi/standard/tasks.py", "themi/migration/removal.py"):
        plant(tmp_path, rel, 'SQL = "DELETE FROM tasks"\n')
    plant(tmp_path, "themi_home/trip_wall.py", 'SQL = "UPDATE trips SET name = 1"\n')
    plant(tmp_path, "themi_home/talk.py", 'WORDS = "update tasks they set"\n')  # words, not SQL
    assert problems(tmp_path, HOMES, NONE) == []


def test_the_outboxs_table_isnt_read_either(tmp_path: Path) -> None:
    text = 'SQL = "SELECT 1 FROM trips t JOIN outbox o ON o.id = t.x"\n'
    plant(tmp_path, "themi_home/trips.py", text)
    plant(tmp_path, "themi/channels/messages.py", text)
    (found,) = problems(tmp_path, HOMES, NONE)
    assert "themi_home/trips.py:1: reads outbox" in found


def test_a_known_breach_that_is_gone_must_leave_the_list(tmp_path: Path) -> None:
    plant(tmp_path, "themi_home/a.py", 'SQL = "DELETE FROM tasks"\n')
    known = frozenset({("themi_home/a.py", "tasks"), ("themi_home/b.py", "tasks")})
    (gone,) = problems(tmp_path, HOMES, known)
    assert gone.startswith("themi_home/b.py: no longer changes tasks; remove it from KNOWN")


def test_a_core_migration_that_makes_a_features_table_is_caught(tmp_path: Path) -> None:
    schema = "themi/storage/schema"
    plant(tmp_path, f"{schema}/0178_parcels.sql", "CREATE TABLE trips (id INTEGER);\n")  # old
    plant(tmp_path, f"{schema}/0301_more.sql", "CREATE TABLE members (id INTEGER);\n")  # core's
    assert problems(tmp_path, HOMES, NONE) == []
    plant(tmp_path, f"{schema}/0302_trip.sql", "CREATE TABLE IF NOT EXISTS trips (id INTEGER);\n")
    (found,) = problems(tmp_path, HOMES, NONE)
    assert "0302_trip.sql: makes trips, a feature's table" in found
    plant(tmp_path, f"{schema}/0302_trip.sql", "CREATE TABLE widgets (id INTEGER);\n")
    assert len(problems(tmp_path, HOMES, NONE)) == 1  # nobody's said whose: not the core's
