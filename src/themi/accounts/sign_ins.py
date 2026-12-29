"""Signing in at another company's site and coming back (OAuth): what Themi keeps meanwhile.
Google's and Microsoft's use it.

The state goes with the browser and only its hash is kept, in `oauth_states`, with the PKCE
verifier encrypted, for 10 minutes. It works once, and only at the address it was made for, so
one company's can't be finished at the other's.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from themi import clock
from themi.localtime import to_utc_iso
from themi.storage.db import Database
from themi.storage.secrets import Cipher, Secret

Purpose = Literal["signin", "link"]
STATE_TTL = timedelta(minutes=10)


class SignInGone(Exception):
    """Something to tell the person, in plain words."""


@dataclass(frozen=True)
class Begun:
    state: str
    challenge: str  # PKCE's, S256


@dataclass(frozen=True)
class Claimed:
    purpose: Purpose
    member_id: int | None
    verifier: Secret = field(repr=False)


def _hash(state: str) -> str:
    return hashlib.sha256(state.encode()).hexdigest()


def code_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


class SignIns:
    def __init__(self, db: Database, cipher: Cipher) -> None:
        self.db = db
        self.cipher = cipher

    def begin(self, purpose: Purpose, redirect_uri: str, member_id: int | None) -> Begun:
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)  # 86 characters: within PKCE's 43-128
        now = clock.now()
        self.db.execute(
            "INSERT INTO oauth_states (state_hash, purpose, member_id, code_verifier, "
            "redirect_uri, created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                _hash(state),
                purpose,
                member_id,
                self.cipher.encrypt(verifier),
                redirect_uri,
                to_utc_iso(now),
                to_utc_iso(now + STATE_TTL),
            ),
        )
        return Begun(state, code_challenge(verifier))

    def claim(self, state: str, redirect_uri: str) -> Claimed:
        """The one it was made for. It's used up either way."""
        now = clock.now()
        with self.db.transaction():
            row = self.db.one(
                "SELECT * FROM oauth_states WHERE state_hash = ? AND used_at IS NULL",
                (_hash(state),),
            )
            if row is None or datetime.fromisoformat(row["expires_at"]) <= now:
                raise SignInGone("That sign-in attempt has expired or was already used.")
            self.db.execute(
                "UPDATE oauth_states SET used_at = ? WHERE state_hash = ?",
                (to_utc_iso(now), _hash(state)),
            )
        if row["redirect_uri"] != redirect_uri:
            raise SignInGone("That sign-in came back to the wrong address.")
        return Claimed(row["purpose"], row["member_id"], self.cipher.decrypt(row["code_verifier"]))

    def forget_expired(self) -> int:
        return self.db.update(
            "DELETE FROM oauth_states WHERE expires_at <= ?",
            (to_utc_iso(clock.now() - timedelta(days=1)),),
        )
