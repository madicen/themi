"""MG2 (Account Migration Plan, "The bundle: Pairing"): two Themis pair once.

On the target, an admin shows a one-time code (good for 15 minutes, once). On the source,
an admin enters the target's address and the code; the source sends its public keys with the
code, signed, and the target answers with its own, signed. Each keeps the other in its
paired list; either can remove it. A bundle from a Themi not in the list is refused.

The two keys of each Themi are made once; their private halves are kept encrypted with the
instance's secret key.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import httpx

from themi import clock
from themi.accounts import Member
from themi.localtime import to_utc_iso
from themi.migration import crypto
from themi.outside import Home
from themi.storage.db import Database
from themi.storage.secrets import Cipher

CODE_LIFE = timedelta(minutes=15)
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L: read off a screen
MISSES = 5  # wrong codes in a row void every code still showing
PATH = "/migration/pair"

Send = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]


class PairingError(Exception):
    """Said to the admin as it is."""


class NotPaired(PairingError):
    pass


@dataclass(frozen=True)
class Identity:
    sign_private: bytes
    box_private: bytes
    sign_public: str
    box_public: str


@dataclass(frozen=True)
class Peer:
    id: int
    name: str
    url: str
    sign_public: str
    box_public: str
    paired_at: datetime


def _hash(code: str) -> str:
    return hashlib.sha256(code.replace("-", "").upper().encode()).hexdigest()


def _offer_bytes(offer: dict[str, Any]) -> bytes:
    fields = {k: offer[k] for k in ("code", "name", "url", "sign_public", "box_public")}
    return json.dumps(fields, sort_keys=True).encode()


async def post_json(url: str, body: dict[str, Any]) -> dict[str, Any]:
    """The real send: the other Themi's pairing address, over HTTPS."""
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(url.rstrip("/") + PATH, json=body)
    if response.status_code != 200:
        try:
            why = str(response.json().get("error", ""))
        except ValueError:
            why = ""
        raise PairingError(why or f"The other Themi answered {response.status_code}.")
    return dict(response.json())


class Pairing:
    """MG2 (`keys.pairing`)."""

    def __init__(
        self, db: Database, cipher: Cipher, name: str, url: str, *, home: Home | None = None
    ) -> None:
        self.home = home  # TP3: set with Private on
        self.db = db
        self.cipher = cipher
        self.name = name
        self.url = url
        self.misses = 0

    # ----- this Themi's keys ------------------------------------------------------------

    def identity(self) -> Identity:
        row = self.db.one("SELECT * FROM migration_identity WHERE id = 1")
        if row is None:
            sign_private, box_private = crypto.new_keys()
            self.db.execute(
                "INSERT INTO migration_identity (id, sign_private, box_private, sign_public, "
                "box_public, created_at) VALUES (1, ?, ?, ?, ?, ?)",
                (self.cipher.encrypt_bytes(sign_private), self.cipher.encrypt_bytes(box_private),
                 crypto.sign_public(sign_private), crypto.box_public(box_private),
                 to_utc_iso(clock.now())),
            )  # fmt: skip
            row = self.db.one("SELECT * FROM migration_identity WHERE id = 1")
            assert row is not None
        return Identity(
            self.cipher.decrypt_bytes(row["sign_private"]),
            self.cipher.decrypt_bytes(row["box_private"]),
            row["sign_public"],
            row["box_public"],
        )

    def _offer(self, code: str) -> dict[str, Any]:
        me = self.identity()
        offer: dict[str, Any] = {
            "code": code, "name": self.name, "url": self.url,
            "sign_public": me.sign_public, "box_public": me.box_public,
        }  # fmt: skip
        offer["signature"] = crypto.sign(me.sign_private, _offer_bytes(offer))
        return offer

    # ----- on the target: the code ------------------------------------------------------

    def new_code(self, admin: Member) -> str:
        if not admin.is_admin:
            raise PermissionError("Only an admin pairs Themis.")
        raw = "".join(secrets.choice(ALPHABET) for _ in range(12))
        code = f"{raw[:4]}-{raw[4:8]}-{raw[8:]}"
        now = clock.now()
        self.db.execute(
            "INSERT INTO migration_codes (code_hash, created_by, created_at, expires_at) "
            "VALUES (?, ?, ?, ?)",
            (_hash(code), admin.id, to_utc_iso(now), to_utc_iso(now + CODE_LIFE)),
        )
        self.misses = 0
        return code

    def accept(self, offer: dict[str, Any]) -> dict[str, Any]:
        """The source's offer, on the target: the code once and in time, the source's own
        signature over it; then the target's answer, signed."""
        code = str(offer.get("code", ""))
        row = self.db.one(
            "SELECT * FROM migration_codes WHERE code_hash = ? AND used_at IS NULL",
            (_hash(code),),
        )
        now = clock.now()
        if row is None or datetime.fromisoformat(row["expires_at"]) <= now:
            self.misses += 1
            if self.misses >= MISSES:
                self.db.execute(
                    "UPDATE migration_codes SET used_at = ? WHERE used_at IS NULL",
                    (to_utc_iso(now),),
                )
            raise PairingError("That code isn't right, or it has run out. Show a new one.")
        try:
            crypto.verify(str(offer["sign_public"]), _offer_bytes(offer), str(offer["signature"]))
        except (KeyError, crypto.CryptoError) as exc:
            raise PairingError("The other Themi's offer isn't signed by its own key.") from exc
        self.db.execute(
            "UPDATE migration_codes SET used_at = ? WHERE code_hash = ?",
            (to_utc_iso(now), row["code_hash"]),
        )
        self._keep(offer, row["created_by"])
        return self._offer(code)

    # ----- on the source: entering it ------------------------------------------------------

    async def pair(self, admin: Member, url: str, code: str, send: Send = post_json) -> Peer:
        if not admin.is_admin:
            raise PermissionError("Only an admin pairs Themis.")
        if self.home is not None and not await self.home.check(url):  # TP3
            raise PairingError(
                "Private is on, so this Themi pairs only with one on your home network."
            )
        code = code.strip().upper()
        answer = await send(url, self._offer(code))
        try:
            crypto.verify(
                str(answer["sign_public"]), _offer_bytes(answer), str(answer["signature"])
            )
        except (KeyError, crypto.CryptoError) as exc:
            raise PairingError("The other Themi's answer isn't signed by its own key.") from exc
        if str(answer.get("code", "")).upper() != code:
            raise PairingError("The other Themi answered for another code.")
        return self._keep(answer, admin.id)

    def _keep(self, offer: dict[str, Any], by: int | None) -> Peer:
        if offer["sign_public"] == self.identity().sign_public:
            raise PairingError("That's this Themi's own code.")
        self.db.execute(
            "INSERT INTO migration_peers (name, url, sign_public, box_public, paired_by, "
            "paired_at) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (sign_public) DO UPDATE SET "
            "name = excluded.name, url = excluded.url, box_public = excluded.box_public",
            (str(offer["name"]), str(offer["url"]), str(offer["sign_public"]),
             str(offer["box_public"]), by, to_utc_iso(clock.now())),
        )  # fmt: skip
        return self.peer(str(offer["sign_public"]))

    # ----- the list -----------------------------------------------------------------------

    def _peer(self, row: dict[str, Any]) -> Peer:
        return Peer(
            row["id"], row["name"], row["url"], row["sign_public"], row["box_public"],
            datetime.fromisoformat(row["paired_at"]),
        )  # fmt: skip

    def peers(self) -> list[Peer]:
        return [self._peer(r) for r in self.db.query("SELECT * FROM migration_peers ORDER BY id")]

    def peer(self, sign_public: str) -> Peer:
        """A paired Themi, by its signing key; NotPaired for any other."""
        row = self.db.one("SELECT * FROM migration_peers WHERE sign_public = ?", (sign_public,))
        if row is None:
            raise NotPaired("This Themi isn't paired with that one.")
        return self._peer(row)

    def peer_by_id(self, peer_id: int) -> Peer:
        row = self.db.one("SELECT * FROM migration_peers WHERE id = ?", (peer_id,))
        if row is None:
            raise NotPaired("This Themi isn't paired with that one.")
        return self._peer(row)

    def remove(self, admin: Member, peer_id: int) -> None:
        if not admin.is_admin:
            raise PermissionError("Only an admin removes a paired Themi.")
        self.db.execute("DELETE FROM migration_peers WHERE id = ?", (peer_id,))
