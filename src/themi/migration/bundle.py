"""MG3 (Account Migration Plan, "The bundle"): export, the dry run and the bundle.

A member's rows are found by the ownership registry (MG1): each member-owned table by its
owner column, or through its parent. "history" and "energy" go only if she chooses.

- The dry run counts what would go, per data class, and what stays behind, before anything
  leaves.
- The bundle: a manifest (format, schema versions, the member, data classes with their row
  counts and hashes, attachments) and one file per data class, plus attachments (every blob,
  by its hash). It's encrypted to the target's key and signed by the source.
- Secrets never travel. Local tables (sign-ins, linked accounts and their tokens, her AI
  keys) are never read, and a member-owned column encrypted with this Themi's key is opened
  for the sealed bundle only, to be encrypted again with the new Themi's key.
- A reference to another member of the old household becomes a plain name
  (`{"$person": "Erin"}`); her own id becomes `{"$me": true}`.
"""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from themi import clock
from themi.localtime import to_utc_iso
from themi.migration import crypto
from themi.migration import ownership as own
from themi.migration.pairing import Identity, Peer
from themi.storage.db import Database
from themi.storage.secrets import Cipher

FORMAT = 1
ACCOUNT = "account"  # the core's tables that aren't a choice: profile, settings, tasks, lists
CLASS_WORDS = {
    ACCOUNT: "Profile, settings, tasks, routines, lists and reminders",
    own.HISTORY: "Chats, and what Themi learned about you",
    own.ENERGY: "Energy history",
}


class BundleError(Exception):
    """A bundle that can't be read: said to the person as it is."""


@dataclass(frozen=True)
class ClassCount:
    name: str
    words: str
    rows: int
    tables: dict[str, int]


@dataclass(frozen=True)
class DryRun:
    goes: list[ClassCount]
    left_out: list[ClassCount]  # what she chose not to bring: deleted at purge
    stays: list[str]  # what stays behind, in words


@dataclass
class Contents:
    """An opened bundle: its manifest, files and attachments (MG4 reads it)."""

    manifest: dict[str, Any]
    files: dict[str, dict[str, list[dict[str, Any]]]] = field(default_factory=dict)
    attachments: dict[str, bytes] = field(default_factory=dict)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def class_of(track: str, owned: own.Owned) -> str:
    if owned.choice:
        return owned.choice
    return ACCOUNT if track == "core" else track


class Exporter:
    def __init__(
        self,
        db: Database,
        cipher: Cipher,
        registry: Mapping[str, tuple[str, own.Owned]],
        titles: Mapping[str, str] | None = None,
    ) -> None:
        self.db = db
        self.cipher = cipher
        self.have = own.table_names(db)
        self.registry = {t: v for t, v in registry.items() if t in self.have}
        self.titles = dict(titles or {})

    # ----- whose rows ---------------------------------------------------------------------

    def _ids_sql(self, table: str) -> tuple[str, tuple[Any, ...]]:
        """SQL for the ids of `table`'s rows that are hers (one `?` for her id)."""
        where, params = self.where_hers(table)
        return f"SELECT id FROM {table} WHERE {where}", params

    def where_hers(self, table: str) -> tuple[str, tuple[Any, ...]]:
        owned = self.registry[table][1]
        if owned.by:
            return f"{owned.by} = ?", ()
        assert owned.via is not None
        parent, column = owned.via
        inner, params = self._ids_sql(parent)
        return f"{column} IN ({inner})", params

    def rows(self, table: str, member_id: int) -> list[dict[str, Any]]:
        where, _ = self.where_hers(table)
        count = where.count("?")
        return self.db.query(f"SELECT * FROM {table} WHERE {where}", (member_id,) * count)

    def mine(self, kinds: Iterable[own.Ownership]) -> dict[str, tuple[str, own.Owned]]:
        wanted = set(kinds)
        return {
            t: v for t, v in self.registry.items()
            if v[1].kind in wanted and (v[1].by or v[1].via)
        }  # fmt: skip

    def words(self, name: str) -> str:
        return CLASS_WORDS.get(name) or self.titles.get(name, name.replace("_", " ").title())

    # ----- the dry run --------------------------------------------------------------------

    def counts(self, member_id: int) -> dict[str, dict[str, int]]:
        found: dict[str, dict[str, int]] = {}
        for table, (track, owned) in sorted(self.mine([own.Ownership.MEMBER]).items()):
            n = len(self.rows(table, member_id))
            if n:
                found.setdefault(class_of(track, owned), {})[table] = n
        return found

    def dry_run(self, member_id: int, choices: set[str]) -> DryRun:
        counts = self.counts(member_id)
        goes, left_out = [], []
        for name, tables in sorted(counts.items()):
            entry = ClassCount(name, self.words(name), sum(tables.values()), tables)
            chosen = name not in (own.HISTORY, own.ENERGY) or name in choices
            (goes if chosen else left_out).append(entry)
        local = sum(len(self.rows(t, member_id)) for t in self.mine([own.Ownership.LOCAL]))
        stays = [
            "Everything the household owns: the family calendar, shared lists and chores, the "
            "pantry, the car, devices, recipes, and the records parents keep.",
            "Shared things (places, messages passed between you) stay; you can take a copy.",
        ]
        if local:
            stays.append(
                "Sign-ins, linked accounts and keys stay and are deleted at the end: you "
                "link them again on the new Themi."
            )
        return DryRun(goes, left_out, stays)

    # ----- the bundle ---------------------------------------------------------------------

    def _value(
        self, value: Any, column: str, member_id: int, people: dict[str, dict[int, str]],
        owned: own.Owned, attachments: dict[str, bytes],
    ) -> Any:  # fmt: skip
        if value is None:
            return None
        if column in owned.sealed:
            raw = value if isinstance(value, bytes) else str(value).encode()
            return {"$text": self.cipher.decrypt(raw).reveal()}
        if column in owned.sealed_bytes:
            value = self.cipher.decrypt_bytes(bytes(value))
        if column in people:
            if value == member_id:
                return {"$me": True}
            return {"$person": people[column].get(int(value), "")}
        if isinstance(value, bytes):
            key = _sha(value)
            attachments[key] = value
            return {"$file": key}
        return value

    def _people_columns(self, table: str) -> list[str]:
        fks = self.db.query(f"PRAGMA foreign_key_list({table})")
        found = [r["from"] for r in fks if r["table"] == "members"]
        if table == "members":
            found.append("id")
        return found

    def export(self, member_id: int, choices: set[str]) -> Contents:
        names = {r["id"]: r["name"] for r in self.db.query("SELECT id, name FROM members")}
        files: dict[str, dict[str, list[dict[str, Any]]]] = {}
        attachments: dict[str, bytes] = {}
        for table, (track, owned) in sorted(self.mine([own.Ownership.MEMBER]).items()):
            name = class_of(track, owned)
            if name in (own.HISTORY, own.ENERGY) and name not in choices:
                continue
            people = {c: names for c in self._people_columns(table)}
            rows = [
                {c: self._value(v, c, member_id, people, owned, attachments)
                 for c, v in row.items()}
                for row in self.rows(table, member_id)
            ]  # fmt: skip
            if rows:
                files.setdefault(name, {})[table] = rows
        versions = {
            r["track"]: r["version"]
            for r in self.db.query(
                "SELECT track, MAX(version) AS version FROM schema_version GROUP BY track"
            )
        }
        manifest: dict[str, Any] = {
            "format": FORMAT,
            "schema": versions,
            "member": {"id": member_id, "name": names.get(member_id, "")},
            "classes": {},
            "attachments": {k: len(v) for k, v in attachments.items()},
            "made_at": to_utc_iso(clock.now()),
        }
        return Contents(manifest, files, attachments)


# ----- packing and sealing --------------------------------------------------------------------


def _dumps(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def pack(contents: Contents) -> bytes:
    """The bundle's inside: the manifest (with each file's rows and hash) and the files."""
    files: dict[str, str] = {}
    manifest = dict(contents.manifest)
    classes: dict[str, Any] = {}
    for name, tables in sorted(contents.files.items()):
        data = _dumps(tables)
        files[f"classes/{name}.json"] = base64.b64encode(data).decode()
        classes[name] = {
            "file": f"classes/{name}.json",
            "rows": {t: len(rows) for t, rows in tables.items()},
            "sha256": _sha(data),
        }
    for key, data in sorted(contents.attachments.items()):
        files[f"attachments/{key}"] = base64.b64encode(data).decode()
    manifest["classes"] = classes
    manifest["attachments"] = {k: _sha(v) for k, v in contents.attachments.items()}
    return _dumps({"manifest": manifest, "files": files})


def unpack(inner: bytes) -> Contents:
    """The inside back, every hash checked."""
    try:
        body = json.loads(inner)
        manifest, files = body["manifest"], body["files"]
        contents = Contents(manifest)
        for name, about in manifest["classes"].items():
            data = base64.b64decode(files[about["file"]])
            if _sha(data) != about["sha256"]:
                raise BundleError(f"The bundle's {name} doesn't match its hash.")
            contents.files[name] = json.loads(data)
        for key, sha in manifest["attachments"].items():
            data = base64.b64decode(files[f"attachments/{key}"])
            if _sha(data) != sha or key != sha:
                raise BundleError("An attachment doesn't match its hash.")
            contents.attachments[key] = data
    except (KeyError, TypeError, ValueError) as exc:
        raise BundleError("That isn't a Themi bundle, or it's damaged.") from exc
    made = manifest.get("format")
    if not isinstance(made, int) or made > FORMAT:
        raise BundleError("That bundle is from a newer Themi: update this one first.")
    return contents


def seal(contents: Contents, me: Identity, to: Peer) -> bytes:
    """The bundle file: encrypted to the target, signed by this Themi."""
    sealed = crypto.seal(to.box_public, pack(contents))
    outer = {
        "themi_bundle": FORMAT,
        "from": me.sign_public,
        "to": to.sign_public,
        "sealed": base64.b64encode(sealed).decode(),
        "signature": crypto.sign(me.sign_private, sealed),
    }
    return _dumps(outer)


def outer_of(data: bytes) -> dict[str, Any]:
    try:
        outer = json.loads(data)
        if not isinstance(outer, dict) or "themi_bundle" not in outer:
            raise ValueError
        return outer
    except ValueError as exc:
        raise BundleError("That isn't a Themi bundle.") from exc


def open_bundle(data: bytes, me: Identity, sender: Peer) -> Contents:
    """A bundle from a paired Themi: its signature, then its seal, then its hashes."""
    outer = outer_of(data)
    if outer.get("from") != sender.sign_public or outer.get("to") != me.sign_public:
        raise BundleError("That bundle isn't from that Themi to this one.")
    sealed = base64.b64decode(str(outer.get("sealed", "")))
    try:
        crypto.verify(sender.sign_public, sealed, str(outer.get("signature", "")))
        inner = crypto.open_sealed(me.box_private, sealed)
    except crypto.CryptoError as exc:
        raise BundleError(f"The bundle was refused: {exc}.") from exc
    return unpack(inner)
