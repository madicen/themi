"""Fresh, fully migrated in-memory databases, fast.

Running every migration costs a few hundred milliseconds, which thousands of tests
can't afford. Each test process migrates one template once and every test gets a
copy of it (SQLite's backup), so tests stay isolated without paying for the
migrations again. Tests of the migrations themselves still build databases by hand.

AR1a: the template holds every installed module's tables too, not only the core's, or each
app a test built ran every module's track again (two thirds of `build_app`'s time). So a
test's database has tables of modules its app didn't load; `core_db()` has the core's alone,
as a Themi without those modules has (tests/scenarios/test_absent_modules.py uses it).
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

from themi.config import available_modules
from themi.migration import ownership
from themi.storage import open_database
from themi.storage.db import Database


@cache
def _core() -> Database:
    return open_database(":memory:")


@cache
def _template() -> Database:
    db = Database(":memory:")
    db.copy_from(_core())
    ownership.build(db, available_modules().values())  # each module's track, in order
    return db


def _copy(of: Database) -> Database:
    db = Database(":memory:")
    db.copy_from(of)
    return db


def migrated_db() -> Database:
    """A new in-memory database at the latest schema, sharing nothing with any other."""
    return _copy(_template())


def core_db() -> Database:
    """The same with only the core's tables: a module's come when an app loads it."""
    return _copy(_core())


def migrated_file(path: str | Path) -> Database:
    """`open_database(path)` for a test, without paying for the migrations on a new file:
    a missing file starts as a copy of the template, so there's nothing left to apply. An
    existing file is opened (and migrated) as it is."""
    if not Path(path).exists():
        new = Database(path)
        try:
            new.copy_from(_template())
        finally:
            new.close()
    return open_database(path)
