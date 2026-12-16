"""MG5, MG7: removing a member's own rows and this Themi's workings about her (sign-ins,
linked accounts and their tokens, keys): the old copy at the purge, or (MG7) the copy a
cancelled move brought in. Deepest via-chains first, then her member row; a receipt per
table is the caller's."""

from __future__ import annotations

import sqlite3

from themi.migration import ownership as own
from themi.migration.bundle import Exporter
from themi.storage.db import Database


def _depth(exporter: Exporter, table: str) -> int:
    owned = exporter.registry[table][1]
    return 0 if owned.via is None else 1 + _depth(exporter, owned.via[0])


def remove_rows(db: Database, exporter: Exporter, member_id: int) -> dict[str, int]:
    """Her member-owned and local rows, deleted; returns rows per table."""
    tables = exporter.mine([own.Ownership.MEMBER, own.Ownership.LOCAL])
    deleted: dict[str, int] = {}
    for table in sorted(tables, key=lambda t: -_depth(exporter, t)):
        if table == "members":
            continue
        where, _ = exporter.where_hers(table)
        params = (member_id,) * where.count("?")
        n = db.one(f"SELECT COUNT(*) AS n FROM {table} WHERE {where}", params)
        if n and n["n"]:
            db.execute(f"DELETE FROM {table} WHERE {where}", params)
            deleted[table] = n["n"]
    return deleted


def remove_member(db: Database, member_id: int, name: str) -> None:
    """Her member row; if something of the household's still names her, it's anonymised."""
    try:
        db.execute("DELETE FROM members WHERE id = ?", (member_id,))
    except sqlite3.IntegrityError:
        db.execute(
            "UPDATE members SET name = ?, email = NULL, telegram_user_id = NULL, "
            "birth_date = NULL, nickname = '' WHERE id = ?",
            (f"Moved away ({name})", member_id),
        )
