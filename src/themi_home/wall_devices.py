"""WL1: the household's paired frames, and the codes that pair them."""

from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from themi import clock
from themi.accounts import Member
from themi.localtime import to_utc_iso
from themi.storage.db import Database

CODE_TTL = timedelta(minutes=10)
MISSES_ALLOWED = 5
LOCKED_FOR = timedelta(minutes=10)
WALL_COOKIE = "themi_wall"
DEFAULT_NAME = "Wall"


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


@dataclass(frozen=True)
class WallDevice:
    id: int
    name: str
    csrf_token: str
    paired_at: datetime
    last_seen_at: datetime
    display: str | None = None
    layout: str | None = None  # WL10: None follows the screen
    app_version: str | None = None  # AP2: the Themi app's, when it's shown in the app


# F52a: how a frame's page says it's shown (the Themi-Wall-Display header), and what Wall
# frames says about it.
DISPLAY_HEADER = "Themi-Wall-Display"
DISPLAYS = {
    "app": "The Themi app",  # AP2
    "fullscreen": "Full screen app",
    "fullscreen-api": "Full screen from its button",  # F74a
    "standalone": "In its own window, with Android's bars",
    "browser": "In a Chrome tab: see the guide",
}

# AP2: how the Themi app names itself, at the end of its user agent.
APP_AGENT = re.compile(r"(?:^|\s)ThemiApp/(\d{1,3}\.\d{1,3}\.\d{1,3})$")


def app_version(agent: str | None) -> str | None:
    """The app's version from a request's user agent, or None for anything else."""
    found = APP_AGENT.search(agent or "")
    return found[1] if found else None


# WL10: each frame's Layout. None (no row value) follows the screen's shape.
LAYOUTS = {
    "": "Follow the screen",
    "portrait": "Always portrait",
    "landscape": "Always landscape",
}


class WallDevices:
    """The household's paired frames and the codes that pair them."""

    def __init__(self, db: Database) -> None:
        self.db = db

    # ----- pairing ---------------------------------------------------------------------

    def new_code(self, admin: Member) -> str:
        """A fresh 6-digit code; any earlier code still open stops working."""
        now = clock.now()
        code = f"{secrets.randbelow(10**6):06d}"
        with self.db.transaction():
            self.db.execute(
                "UPDATE wall_pairing_codes SET used_at = ? WHERE used_at IS NULL",
                (to_utc_iso(now),),
            )
            self.db.execute(
                "INSERT OR REPLACE INTO wall_pairing_codes "
                "(code_hash, created_by, created_at, expires_at) VALUES (?, ?, ?, ?)",
                (_hash(code), admin.id, to_utc_iso(now), to_utc_iso(now + CODE_TTL)),
            )
        return code

    def locked(self) -> bool:
        since = to_utc_iso(clock.now() - LOCKED_FOR)
        misses = self.db.scalar("SELECT COUNT(*) FROM wall_pairing_misses WHERE at > ?", (since,))
        return int(misses or 0) >= MISSES_ALLOWED

    def pair(self, code: str, name: str = "") -> str | None:
        """The new frame's token, or None for a wrong, used or expired code (or while
        pairing is locked)."""
        if self.locked():
            return None
        now = clock.now()
        cleaned = "".join(ch for ch in code if ch.isdigit())
        with self.db.transaction():
            row = self.db.one(
                "SELECT code_hash, created_by, expires_at FROM wall_pairing_codes "
                "WHERE code_hash = ? AND used_at IS NULL",
                (_hash(cleaned),),
            )
            if row is None or datetime.fromisoformat(row["expires_at"]) <= now:
                self.db.execute(
                    "INSERT INTO wall_pairing_misses (at) VALUES (?)", (to_utc_iso(now),)
                )
                return None
            self.db.execute(
                "UPDATE wall_pairing_codes SET used_at = ? WHERE code_hash = ?",
                (to_utc_iso(now), row["code_hash"]),
            )
            self.db.execute("DELETE FROM wall_pairing_misses")
            token = secrets.token_urlsafe(32)
            self.db.execute(
                "INSERT INTO wall_devices (name, token_hash, csrf_token, paired_by, paired_at, "
                "last_seen_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    name.strip()[:60] or DEFAULT_NAME,
                    _hash(token),
                    secrets.token_urlsafe(24),
                    row["created_by"],
                    to_utc_iso(now),
                    to_utc_iso(now),
                ),
            )
        return token

    # ----- frames ------------------------------------------------------------------------

    def device(
        self, token: str | None, display: str | None = None, agent: str | None = None
    ) -> WallDevice | None:
        """The frame this cookie belongs to, marked as seen now; None when it's unknown or
        revoked. A known `display` (F52a) is kept with it, and the app's version from the
        user `agent` (AP2); anything else leaves them be."""
        if not token:
            return None
        row = self.db.one(
            "SELECT * FROM wall_devices WHERE token_hash = ? AND revoked_at IS NULL",
            (_hash(token),),
        )
        if row is None:
            return None
        now = clock.now()
        shown, version = row["display"], row["app_version"]
        if display in DISPLAYS:
            shown, version = display, app_version(agent) if display == "app" else None
        self.db.execute(
            "UPDATE wall_devices SET last_seen_at = ?, display = ?, app_version = ? WHERE id = ?",
            (to_utc_iso(now), shown, version, row["id"]),
        )
        return _device(
            {**row, "last_seen_at": to_utc_iso(now), "display": shown, "app_version": version}
        )

    def all(self) -> list[WallDevice]:
        rows = self.db.query(
            "SELECT * FROM wall_devices WHERE revoked_at IS NULL ORDER BY paired_at"
        )
        return [_device(row) for row in rows]

    def set_layout(self, device_id: int, layout: str) -> bool:
        """WL10: hold a frame to `layout` ("portrait", "landscape"), or "" to follow the
        screen. False for an unknown layout or a frame that's gone."""
        if layout not in LAYOUTS:
            return False
        return (
            self.db.update(
                "UPDATE wall_devices SET layout = ? WHERE id = ? AND revoked_at IS NULL",
                (layout or None, device_id),
            )
            > 0
        )

    def revoke(self, device_id: int) -> bool:
        return (
            self.db.update(
                "UPDATE wall_devices SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
                (to_utc_iso(clock.now()), device_id),
            )
            > 0
        )


def _device(row: dict) -> WallDevice:
    return WallDevice(
        row["id"],
        row["name"],
        row["csrf_token"],
        datetime.fromisoformat(row["paired_at"]),
        datetime.fromisoformat(row["last_seen_at"]),
        row["display"],
        row["layout"],
        row["app_version"],
    )
