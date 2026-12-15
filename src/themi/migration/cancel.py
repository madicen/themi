"""MG7 (Account Migration Plan, "How a move runs": until the window ends she can cancel, and
the old copy becomes her live account again): a cancel reaches the new Themi.

On the old Themi, cancelling a move in its hand-over queues a notice for the new one: signed
by this Themi's paired key, no more than five minutes old, naming the bundle by its hash and
nothing else. It's sent at once and again (job `migration.notices`) until it's answered.

On the new Themi (`POST /migration/notice`), a bundle only staged is dropped, and a bundle
brought in is undone: her copy there is removed the way the purge removes one, with a receipt
per table and an `in` audit record. The bundle is refused if it's brought again.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import httpx

from themi import clock
from themi.localtime import to_utc_iso
from themi.migration import crypto
from themi.migration import ownership as own
from themi.migration.bundle import Exporter
from themi.migration.pairing import NotPaired, Pairing, PairingError
from themi.migration.removal import remove_member, remove_rows
from themi.storage.db import Database

PATH = "/migration/notice"
FRESH = timedelta(minutes=5)
CANCELLED_KIND = "migration.cancelled"  # the new Themi's admins hear of it, once

Send = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]


def bundle_sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _signed_bytes(body: dict[str, Any]) -> bytes:
    fields = {k: body[k] for k in ("sha", "what", "from", "at")}
    return json.dumps(fields, sort_keys=True).encode()


async def post_notice(url: str, body: dict[str, Any]) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(url.rstrip("/") + PATH, json=body)
    data = response.json() if response.content else {}
    if response.status_code != 200:
        raise PairingError(
            str(data.get("error", f"The other Themi answered {response.status_code}."))
        )
    return dict(data)


@dataclass(frozen=True)
class Undone:
    """What a cancel notice did here: `found` is "applied", "staged" or "" (nothing)."""

    found: str
    member_name: str
    peer_name: str
    removed: dict[str, int]


class CancelNotices:
    def __init__(
        self,
        db: Database,
        pairing: Pairing,
        exporter: Callable[[], Exporter],
    ) -> None:
        self.db = db
        self.pairing = pairing
        self.exporter = exporter

    # ----- the old Themi tells ---------------------------------------------------------------

    def queue(self, move_id: int | None, peer_id: int, sha: str) -> None:
        self.db.execute(
            "INSERT INTO migration_notices (move_id, peer_id, bundle_sha, what, queued_at) "
            "VALUES (?, ?, ?, 'cancel', ?)",
            (move_id, peer_id, sha, to_utc_iso(clock.now())),
        )

    def unsent_moves(self) -> set[int]:
        """The moves whose cancel the new Themi hasn't heard yet."""
        return {
            r["move_id"]
            for r in self.db.query(
                "SELECT move_id FROM migration_notices WHERE sent_at IS NULL AND move_id IS NOT "
                "NULL"
            )
        }

    async def send_due(self, send: Send | None = None) -> int:
        """Every notice not yet answered, oldest first (a child's before her guardian's);
        returns how many were answered."""
        send = send or post_notice
        me = self.pairing.identity()
        answered = 0
        for row in self.db.query(
            "SELECT * FROM migration_notices WHERE sent_at IS NULL ORDER BY id"
        ):
            body: dict[str, Any] = {
                "sha": row["bundle_sha"], "what": row["what"], "from": me.sign_public,
                "at": to_utc_iso(clock.now()),
            }  # fmt: skip
            body["signature"] = crypto.sign(me.sign_private, _signed_bytes(body))
            try:
                peer = self.pairing.peer_by_id(row["peer_id"])
                await send(peer.url, body)
            except (PairingError, httpx.HTTPError, ValueError) as exc:
                self.db.execute(
                    "UPDATE migration_notices SET tries = tries + 1, last_error = ? WHERE id = ?",
                    (str(exc)[:200], row["id"]),
                )
                continue
            self.db.execute(
                "UPDATE migration_notices SET sent_at = ?, tries = tries + 1, last_error = '' "
                "WHERE id = ?",
                (to_utc_iso(clock.now()), row["id"]),
            )
            answered += 1
        return answered

    # ----- the new Themi answers -------------------------------------------------------------

    def answer(self, body: dict[str, Any]) -> Undone:
        """A notice from the old Themi. NotPaired or PairingError if it isn't one."""
        peer = self.pairing.peer(str(body.get("from", "")))
        try:
            crypto.verify(peer.sign_public, _signed_bytes(body), str(body.get("signature", "")))
        except (KeyError, crypto.CryptoError) as exc:
            raise PairingError("That notice isn't signed by the paired Themi.") from exc
        at = datetime.fromisoformat(str(body["at"]))
        if abs(clock.now() - at) > FRESH:
            raise PairingError("That notice is too old.")
        if body["what"] != "cancel":
            raise PairingError("A notice says a move was cancelled, no more.")
        sha = str(body["sha"])
        now = to_utc_iso(clock.now())
        self.db.execute(
            "INSERT OR IGNORE INTO migration_cancelled (bundle_sha, peer_id, cancelled_at) "
            "VALUES (?, ?, ?)",
            (sha, peer.id, now),
        )
        row = self.db.one(
            "SELECT * FROM migration_imports WHERE bundle_sha = ? AND peer_id = ? AND "
            "cancelled_at IS NULL",
            (sha, peer.id),
        )
        if row is None:  # never brought here, or already undone: nothing to do
            return Undone("", "", peer.name, {})
        removed: dict[str, int] = {}
        found = row["status"]
        if found == "applied" and row["member_id"] is not None:
            member_id = int(row["member_id"])
            self.db.execute(
                "UPDATE migration_family_links SET ended_at = ?, ended_by = 'them' WHERE "
                "side = 'in' AND member_id = ? AND ended_at IS NULL",
                (now, member_id),
            )
            removed = remove_rows(self.db, self.exporter(), member_id)
            remove_member(self.db, member_id, row["member_name"])
            removed["members"] = 1
            for table, rows in removed.items():
                self.db.execute(
                    "INSERT OR REPLACE INTO migration_undo_receipts (import_id, table_name, "
                    "rows, deleted_at) VALUES (?, ?, ?, ?)",
                    (row["id"], table, rows, now),
                )
        self.db.execute(
            "UPDATE migration_imports SET cancelled_at = ?, bundle = x'' WHERE id = ?",
            (now, row["id"]),
        )
        self.db.execute(
            "INSERT INTO migration_audit (direction, event, member_name, peer_name, counts, at) "
            "VALUES ('in', 'cancelled', ?, ?, ?, ?)",
            (row["member_name"], peer.name, json.dumps(removed), now),
        )
        return Undone(found, row["member_name"], peer.name, removed)

    def undo_receipts(self, import_id: int) -> dict[str, int]:
        return {
            r["table_name"]: r["rows"]
            for r in self.db.query(
                "SELECT table_name, rows FROM migration_undo_receipts WHERE import_id = ?",
                (import_id,),
            )
        }


def exporter_for(
    db: Database, cipher: Any, registry: Mapping[str, tuple[str, own.Owned]]
) -> Callable[[], Exporter]:
    return lambda: Exporter(db, cipher, registry)


__all__ = ["PATH", "CancelNotices", "NotPaired", "Undone", "bundle_sha", "post_notice"]
