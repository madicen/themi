"""KB9 and KG4: a read-only card by link (the sitter card, Allie's story for a
grandparent). The link is the key: a random token shown once, of which only the hash is
kept, so a copy of the database opens nothing. No sign-in, never a member."""

from __future__ import annotations

import hashlib
import re
import secrets


def new_token() -> str:
    return secrets.token_urlsafe(24)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def looks_like_token(token: str | None) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_-]{20,64}", token or ""))
