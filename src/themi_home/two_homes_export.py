"""HH22 (Themi Two Homes Plan): everything this Themi keeps about a child, for a guardian, as
plain text: every row of every module's that is the child's, or hangs from one. Secrets (a
link's key, a page's token) and this Themi's own workings are left out, and so is what's the
child's own: their account's, and from the tween stage what they keep to themselves.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from themi import clock
from themi.accounts import Child
from themi.migration import ownership as own
from themi.storage.db import Database
from themi.storage.secrets import Cipher, DecryptionError
from themi_home.privacy_scope import JUST_ME

NOTE = (
    "Everything this home's Themi keeps about {name}, {day}.\n"
    "Themi isn't a legal record: it's what people here wrote down, and what the other home sent, "
    "as they did. Times are in UTC. What {name} keeps private isn't here."
)
SEALED = b"gAAAA"  # how every encrypted value starts
SECRET = ("hash", "token", "key", "sign", "salt")


class ChildExport:
    def __init__(
        self, db: Database, cipher: Cipher, registry: Mapping[str, tuple[str, own.Owned]]
    ) -> None:
        self.db = db
        self.cipher = cipher
        self.registry = registry

    def _tables(self) -> dict[str, list[tuple[str, str]]]:
        """Each table, and what it points at: (its column, the other table)."""
        found = {}
        for table in sorted(own.table_names(self.db)):
            kind = self.registry.get(table)
            # their own account's (chat, journal, facts) is theirs to take, not a parent's
            theirs = kind is not None and (
                kind[1].kind is own.Ownership.LOCAL
                or (kind[0] == "core" and kind[1].kind is own.Ownership.MEMBER)
            )
            if table == "members" or theirs:
                continue
            keys = self.db.query(f"PRAGMA foreign_key_list({table})")
            found[table] = [(k["from"], k["table"]) for k in keys]
        return found

    def rows(self, child_id: int) -> dict[str, list[dict[str, Any]]]:
        tables = self._tables()
        found: dict[str, list[dict[str, Any]]] = {}
        for table, keys in tables.items():
            columns = [c for c, other in keys if other == "members"]
            if columns:
                self._add(found, table, columns, [child_id])
        for _ in range(4):  # what hangs from those, a few deep
            for table, keys in tables.items():
                for column, other in keys:
                    ids = [r["id"] for r in found.get(other, []) if "id" in r]
                    if ids and table not in found:
                        self._add(found, table, [column], ids)
        return found

    def _add(
        self, found: dict[str, list[dict[str, Any]]], table: str, columns: list[str], ids: list[int]
    ) -> None:
        marks = ", ".join("?" * len(ids))
        where = " OR ".join(f"{c} IN ({marks})" for c in columns)
        rows = self.db.query(f"SELECT * FROM {table} WHERE {where}", tuple(ids) * len(columns))
        rows = [r for r in rows if r.get("privacy_scope") != JUST_ME]
        if rows:
            found[table] = rows

    def _said(self, value: Any) -> str:
        """A value to read: what's encrypted opened, and a picture only named."""
        if isinstance(value, str | bytes):
            sealed = value if isinstance(value, bytes) else value.encode()
            if sealed.startswith(SEALED):
                try:
                    value = self.cipher.decrypt(sealed).reveal()
                except DecryptionError:
                    return "(can't be read)"
            elif isinstance(value, bytes):
                return "(a file)"
        said = " ".join(str(value).split())
        return said if len(said) < 5000 else "(a picture)"

    def text(self, child: Child) -> str:
        day = f"{clock.now():%Y-%m-%d}"
        parts = [NOTE.format(name=child.name, day=day), f"Born {child.birth_date.isoformat()}."]
        for table, rows in self.rows(child.id).items():
            parts.append(f"\n{table.replace('_', ' ').capitalize()}")
            for row in rows:
                said = [
                    f"{column.replace('_', ' ')}: {self._said(value)}"
                    for column, value in row.items()
                    if value not in (None, "") and not any(s in column for s in SECRET)
                ]
                parts.append("- " + "; ".join(said))
        return "\n".join(parts) + "\n"


__all__ = ["ChildExport"]
