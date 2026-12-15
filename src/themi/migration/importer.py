"""MG4 (Account Migration Plan, "The bundle: Versions, Ids"; "Safety and privacy"): import.

A bundle arrives in a staging area: it's from a paired Themi, its signature and hashes check
out, or it's refused there. Applying it:

- an older bundle is upgraded first, through `MIGRATORS` (one step per format);
- her member row comes in as a member of this household (not an admin; her Telegram re-pairs
  with this Themi's bot, MG5);
- every row gets a new id here, and its old id is kept as an alias, so a link between her
  items (a list's items, a routine's steps, a task waiting on another) points at the new row.
  A link to something that didn't come (the old household's outbox, another member) is left
  empty; `{"$person": ...}` names are not people here;
- what was encrypted with the old Themi's key is encrypted again with this one's.

Applying is idempotent: the same bundle again changes nothing.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from themi import clock
from themi.localtime import to_utc_iso
from themi.migration import ownership as own
from themi.migration.bundle import FORMAT, BundleError, Contents, open_bundle, outer_of
from themi.migration.pairing import Pairing
from themi.storage.db import Database
from themi.storage.secrets import Cipher

# One step per older format: format n's contents to format n + 1's.
Migrator = Callable[[Contents], Contents]
MIGRATORS: dict[int, Migrator] = {}


@dataclass(frozen=True)
class Staged:
    id: int
    member_name: str
    status: str
    counts: dict[str, int]  # rows per data class
    member_id: int | None


@dataclass
class Report:
    brought: dict[str, int] = field(default_factory=dict)  # table: rows
    not_here: list[str] = field(default_factory=list)  # tables this Themi doesn't keep
    skipped: dict[str, int] = field(default_factory=dict)  # rows that couldn't land


def upgrade(contents: Contents) -> Contents:
    """An older bundle, brought up to this Themi's format one step at a time."""
    made = int(contents.manifest.get("format", 0))
    while made < FORMAT:
        step = MIGRATORS.get(made)
        if step is None:
            raise BundleError(f"This Themi can't read a format-{made} bundle.")
        contents = step(contents)
        made += 1
        contents.manifest["format"] = made
    return contents


class Importer:
    def __init__(
        self,
        db: Database,
        cipher: Cipher,
        pairing: Pairing,
        registry: Mapping[str, tuple[str, own.Owned]],
    ) -> None:
        self.db = db
        self.cipher = cipher
        self.pairing = pairing
        self.registry = registry

    # ----- staging ------------------------------------------------------------------------

    def receive(self, data: bytes) -> Staged:
        """A bundle into the staging area: from a paired Themi (NotPaired otherwise), with its
        signature and hashes checked (BundleError otherwise)."""
        sha = hashlib.sha256(data).hexdigest()
        if self.db.one("SELECT 1 FROM migration_cancelled WHERE bundle_sha = ?", (sha,)):
            raise BundleError("That move was cancelled: its bundle can't be brought in.")
        found = self.db.one("SELECT id FROM migration_imports WHERE bundle_sha = ?", (sha,))
        if found is not None:
            return self.staged(found["id"])
        sender = self.pairing.peer(str(outer_of(data).get("from", "")))
        contents = open_bundle(data, self.pairing.identity(), sender)
        new_id = self.db.execute(
            "INSERT INTO migration_imports (bundle_sha, peer_id, member_name, bundle, "
            "received_at) VALUES (?, ?, ?, ?, ?)",
            (sha, sender.id, str(contents.manifest["member"]["name"]), data,
             to_utc_iso(clock.now())),
        )  # fmt: skip
        return self.staged(new_id)

    def staged(self, import_id: int) -> Staged:
        row = self.db.one("SELECT * FROM migration_imports WHERE id = ?", (import_id,))
        if row is None:
            raise BundleError("There's no such bundle here.")
        contents = self._open(row)
        counts = {
            name: sum(about["rows"].values())
            for name, about in contents.manifest["classes"].items()
        }
        return Staged(row["id"], row["member_name"], row["status"], counts, row["member_id"])

    def _open(self, row: dict[str, Any]) -> Contents:
        sender = self.pairing.peer_by_id(row["peer_id"])
        return open_bundle(bytes(row["bundle"]), self.pairing.identity(), sender)

    # ----- applying -----------------------------------------------------------------------

    def apply(self, import_id: int) -> tuple[int, Report]:
        """Bring the staged bundle in; returns her new member id and what landed. Again, it
        changes nothing."""
        row = self.db.one("SELECT * FROM migration_imports WHERE id = ?", (import_id,))
        if row is None:
            raise BundleError("There's no such bundle here.")
        if row["cancelled_at"] is not None:  # MG7
            raise BundleError("That move was cancelled: its bundle can't be brought in.")
        if row["status"] == "applied":
            report = Report(**json.loads(row["report"]))
            return int(row["member_id"]), report
        contents = upgrade(self._open(row))
        guardian = self._guardian_here(row["peer_id"], contents)
        member_id, report = self._apply(import_id, contents)
        self._settle(member_id, guardian)
        counts = {
            name: sum(about["rows"].values())
            for name, about in contents.manifest["classes"].items()
        }
        peer = self.pairing.peer_by_id(row["peer_id"])
        if key := str(contents.manifest.get("family_link") or ""):  # MG6: her side
            from themi.migration.family_link import FamilyLinks

            FamilyLinks(self.pairing).open_in(key, peer.id, member_id, row["member_name"])
        self.db.execute(
            "INSERT INTO migration_audit (direction, event, member_name, peer_name, counts, at) "
            "VALUES ('in', 'received', ?, ?, ?, ?)",
            (row["member_name"], peer.name, json.dumps(counts), to_utc_iso(clock.now())),
        )
        self.db.execute(
            "UPDATE migration_imports SET status = 'applied', member_id = ?, report = ?, "
            "applied_at = ? WHERE id = ?",
            (member_id, json.dumps(report.__dict__), to_utc_iso(clock.now()), import_id),
        )
        return member_id, report

    def _guardian_here(self, peer_id: int, contents: Contents) -> int | None:
        """MG5: a child comes in only beside a guardian already brought in from that Themi."""
        old = contents.manifest.get("guardian")
        member = contents.files.get("account", {}).get("members", [{}])[0]
        if member.get("kind") != "child":
            return None
        found = None
        if isinstance(old, int):
            found = self.db.one(
                "SELECT a.new_id FROM migration_aliases a JOIN migration_imports i "
                "ON i.id = a.import_id WHERE i.peer_id = ? AND i.status = 'applied' AND "
                "a.table_name = 'members' AND a.old_id = ?",
                (peer_id, old),
            )
        if found is None:
            raise BundleError("Bring a guardian's account in first: a child moves beside them.")
        return int(found["new_id"])

    def _settle(self, member_id: int, guardian: int | None) -> None:
        """MG5: trust tiers back to the lowest for anything touching this household's shared
        things (her own stay); a child linked to the guardian she came with."""
        self.db.execute(
            "DELETE FROM member_tiers WHERE member_id = ? AND category NOT IN "
            "(SELECT name FROM action_categories WHERE scope = 'member')",
            (member_id,),
        )
        if guardian is not None:
            self.db.execute(
                "INSERT OR IGNORE INTO member_guardians (child_id, adult_id, since, given_by) "
                "VALUES (?, ?, ?, ?)",
                (member_id, guardian, to_utc_iso(clock.now()), guardian),
            )

    def _columns(self, table: str) -> dict[str, dict[str, Any]]:
        return {r["name"]: r for r in self.db.query(f"PRAGMA table_info({table})")}

    def _links(self, table: str) -> dict[str, str]:
        return {r["from"]: r["table"] for r in self.db.query(f"PRAGMA foreign_key_list({table})")}

    def _order(self, tables: dict[str, list[dict[str, Any]]]) -> list[str]:
        """Parents first: a table after every other moved table it links to."""
        left = set(tables)
        done: list[str] = []
        while left:
            ready = sorted(
                t for t in left
                if not (set(self._links(t).values()) & (left - {t}))
            )  # fmt: skip
            if not ready:  # a cycle between tables: the rest in name order
                ready = sorted(left)
            done.extend(ready)
            left -= set(ready)
        return done

    def _apply(self, import_id: int, contents: Contents) -> tuple[int, Report]:
        report = Report()
        rows_by_table: dict[str, list[dict[str, Any]]] = {}
        for tables in contents.files.values():
            for table, rows in tables.items():
                rows_by_table.setdefault(table, []).extend(rows)
        have = own.table_names(self.db)
        for table in [t for t in rows_by_table if t not in have]:
            report.not_here.append(table)
            del rows_by_table[table]
        aliases: dict[tuple[str, int], int] = {}
        later: list[tuple[str, int, str, str, int]] = []  # table, new id, column, to, old
        member_id = self._member(import_id, rows_by_table.pop("members", []), contents, aliases)
        for table in self._order(rows_by_table):
            columns, links = self._columns(table), self._links(table)
            owned = self.registry.get(table, ("", own.Owned(own.Ownership.MEMBER)))[1]
            for row in rows_by_table[table]:
                values, waits = self._values(
                    row, columns, links, owned, member_id, contents, aliases, table
                )
                try:
                    new_id = self._insert(table, values, columns)
                except sqlite3.IntegrityError:
                    report.skipped[table] = report.skipped.get(table, 0) + 1
                    continue
                report.brought[table] = report.brought.get(table, 0) + 1
                old = row.get("id")
                if isinstance(old, int) and "id" in columns:
                    aliases[(table, old)] = new_id
                    self._alias(import_id, table, old, new_id)
                later.extend((table, new_id, c, to, v) for c, to, v in waits)
        for table, new_id, column, to, old in later:  # links to rows that came after
            if (to, old) in aliases:
                self.db.execute(
                    f"UPDATE {table} SET {column} = ? WHERE id = ?", (aliases[(to, old)], new_id)
                )
        return member_id, report

    def _alias(self, import_id: int, table: str, old: int, new: int) -> None:
        self.db.execute(
            "INSERT OR IGNORE INTO migration_aliases (import_id, table_name, old_id, new_id) "
            "VALUES (?, ?, ?, ?)",
            (import_id, table, old, new),
        )

    def _member(
        self,
        import_id: int,
        rows: list[dict[str, Any]],
        contents: Contents,
        aliases: dict[tuple[str, int], int],
    ) -> int:
        """Her member row, as a member (not an admin) of this household; no Telegram yet."""
        if len(rows) != 1:
            raise BundleError("The bundle doesn't hold one member.")
        row = dict(rows[0])
        old = int(contents.manifest["member"]["id"])
        columns = self._columns("members")
        values: dict[str, Any] = {}
        for column, value in row.items():
            if column not in columns or column == "id":
                continue
            values[column] = self._plain(value, column, own.CORE["members"], 0, contents)
        values.update(role="member", telegram_user_id=None)
        new_id = self._insert("members", values, columns)
        aliases[("members", old)] = new_id
        self._alias(import_id, "members", old, new_id)
        return new_id

    def _plain(
        self, value: Any, column: str, owned: own.Owned, member_id: int, contents: Contents
    ) -> Any:
        if not isinstance(value, dict):
            return value
        if "$me" in value:
            return member_id
        if "$person" in value:
            return None
        if "$text" in value:
            return self.cipher.encrypt(str(value["$text"]))
        if "$file" in value:
            data = contents.attachments[str(value["$file"])]
            return self.cipher.encrypt_bytes(data) if column in owned.sealed_bytes else data
        return json.dumps(value)

    def _values(
        self,
        row: dict[str, Any],
        columns: dict[str, dict[str, Any]],
        links: dict[str, str],
        owned: own.Owned,
        member_id: int,
        contents: Contents,
        aliases: dict[tuple[str, int], int],
        table: str,
    ) -> tuple[dict[str, Any], list[tuple[str, str, int]]]:
        values: dict[str, Any] = {}
        waits: list[tuple[str, str, int]] = []
        for column, value in row.items():
            if column not in columns or (column == "id" and "id" in columns):
                continue  # a column this Themi doesn't keep; ids are new here
            value = self._plain(value, column, owned, member_id, contents)
            to = links.get(column)
            if to is not None and to != "members" and isinstance(value, int):
                if (to, value) in aliases:
                    value = aliases[(to, value)]
                else:
                    if to == table or to in contents_tables(contents):
                        waits.append((column, to, value))  # comes later: set after
                    value = None
            values[column] = value
        return values, waits

    def _insert(
        self, table: str, values: dict[str, Any], columns: dict[str, dict[str, Any]]
    ) -> int:
        for name, info in columns.items():  # a NOT NULL column left empty: its default
            if values.get(name, 0) is None and info["notnull"] and info["dflt_value"] is not None:
                del values[name]
        names = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        return self.db.execute(
            f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(values.values())
        )


def contents_tables(contents: Contents) -> set[str]:
    return {t for tables in contents.files.values() for t in tables}
