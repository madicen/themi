"""MG6 (Account Migration Plan, "Family link"): after a move she can keep a link to her old
household: a read-only view of the family calendar and the old household as contacts. (The
ask for the shared car joins it with KN3.) Either side ends it at any time.

The old Themi answers only what the link is for, and only to the paired Themi holding the
link's key, in a request signed by that Themi's key and no more than five minutes old.
Nothing else of the old household shows: not anyone's own calendar, tasks or messages.
"""

from __future__ import annotations

import contextlib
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
from themi.migration.pairing import NotPaired, Pairing, PairingError

PATH = "/migration/link"
WHAT = ("calendar", "contacts", "end")  # all a link answers
FRESH = timedelta(minutes=5)
AHEAD = timedelta(days=14)  # the family calendar's view: two weeks

Send = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]


class LinkEnded(PairingError):
    pass


@dataclass(frozen=True)
class Link:
    id: int
    side: str
    key: str
    peer_id: int | None
    member_id: int | None
    member_name: str
    ended: bool


def _link(row: dict[str, Any]) -> Link:
    return Link(
        row["id"], row["side"], row["link_key"], row["peer_id"], row["member_id"],
        row["member_name"], row["ended_at"] is not None,
    )  # fmt: skip


def _signed_bytes(body: dict[str, Any]) -> bytes:
    fields = {k: body[k] for k in ("key", "what", "from", "at")}
    return json.dumps(fields, sort_keys=True).encode()


async def post_link(url: str, body: dict[str, Any]) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(url.rstrip("/") + PATH, json=body)
    data = response.json() if response.content else {}
    if response.status_code == 410:
        raise LinkEnded(str(data.get("error", "The family link has ended.")))
    if response.status_code != 200:
        raise PairingError(
            str(data.get("error", f"The other Themi answered {response.status_code}."))
        )
    return dict(data)


class FamilyLinks:
    """MG6 (`keys.family_links`)."""

    def __init__(self, pairing: Pairing) -> None:
        self.pairing = pairing
        self.db = pairing.db

    # ----- making ----------------------------------------------------------------------------

    def open_out(self, move_id: int, peer_id: int, member_id: int, name: str) -> str:
        """On the old Themi, at the cut-over: the household's side; returns the link's key."""
        key = secrets.token_urlsafe(24)
        self.db.execute(
            "INSERT INTO migration_family_links (side, link_key, peer_id, move_id, member_id, "
            "member_name, created_at) VALUES ('out', ?, ?, ?, NULL, ?, ?)",
            (key, peer_id, move_id, name, to_utc_iso(clock.now())),
        )
        return key

    def open_in(self, key: str, peer_id: int, member_id: int, name: str) -> None:
        """On the new Themi, on import: her side."""
        self.db.execute(
            "INSERT OR IGNORE INTO migration_family_links (side, link_key, peer_id, member_id, "
            "member_name, created_at) VALUES ('in', ?, ?, ?, ?, ?)",
            (key, peer_id, member_id, name, to_utc_iso(clock.now())),
        )

    def links(self, side: str) -> list[Link]:
        return [
            _link(r)
            for r in self.db.query(
                "SELECT * FROM migration_family_links WHERE side = ? ORDER BY id", (side,)
            )
        ]

    def hers(self, member: Member) -> Link | None:
        row = self.db.one(
            "SELECT * FROM migration_family_links WHERE side = 'in' AND member_id = ? AND "
            "ended_at IS NULL ORDER BY id DESC",
            (member.id,),
        )
        return _link(row) if row is not None else None

    def _end(self, link_id: int, by: str) -> None:
        self.db.execute(
            "UPDATE migration_family_links SET ended_at = ?, ended_by = ? WHERE id = ? AND "
            "ended_at IS NULL",
            (to_utc_iso(clock.now()), by, link_id),
        )

    # ----- the old Themi answers -------------------------------------------------------------

    def answer(self, body: dict[str, Any]) -> dict[str, Any]:
        """A request from the new Themi. NotPaired, PairingError or LinkEnded otherwise."""
        peer = self.pairing.peer(str(body.get("from", "")))
        try:
            crypto.verify(peer.sign_public, _signed_bytes(body), str(body.get("signature", "")))
        except (KeyError, crypto.CryptoError) as exc:
            raise PairingError("That request isn't signed by the paired Themi.") from exc
        at = datetime.fromisoformat(str(body["at"]))
        if abs(clock.now() - at) > FRESH:
            raise PairingError("That request is too old.")
        row = self.db.one(
            "SELECT * FROM migration_family_links WHERE side = 'out' AND link_key = ? AND "
            "peer_id = ?",
            (str(body["key"]), peer.id),
        )
        if row is None or row["ended_at"] is not None:
            raise LinkEnded("The family link has ended.")
        what = str(body["what"])
        if what not in WHAT:
            raise PairingError("A family link shows the family calendar and contacts, no more.")
        if what == "end":
            self._end(row["id"], "them")
            return {"ended": True}
        if what == "contacts":
            return {"contacts": self._contacts()}
        return {"calendar": self._calendar()}

    def _contacts(self) -> list[dict[str, str]]:
        return [
            {"name": r["name"]}
            for r in self.db.query(
                "SELECT name FROM members WHERE kind = 'adult' AND name NOT LIKE 'Moved away%' "
                "AND id NOT IN (SELECT member_id FROM migration_moves WHERE member_id IS NOT "
                "NULL AND status = 'handover') ORDER BY id"
            )
        ]

    def _calendar(self) -> list[dict[str, Any]]:
        """The family calendar only (the calendars Themi keeps for the family), two weeks."""
        now = clock.now()
        rows = self.db.query(
            "SELECT DISTINCT event_id, title, location, starts_at, ends_at, all_day "
            "FROM calendar_entries WHERE calendar_id IN (SELECT calendar_id FROM calendars) "
            "AND ends_at > ? AND starts_at < ? ORDER BY starts_at",
            (to_utc_iso(now), to_utc_iso(now + AHEAD)),
        )
        return [
            {"title": r["title"], "location": r["location"], "starts": r["starts_at"],
             "ends": r["ends_at"], "all_day": bool(r["all_day"])}
            for r in rows
        ]  # fmt: skip

    # ----- the new Themi asks ----------------------------------------------------------------

    async def ask(self, member: Member, what: str, send: Send = post_link) -> dict[str, Any]:
        link = self.hers(member)
        if link is None or link.peer_id is None:
            raise LinkEnded("There's no family link.")
        peer = self.pairing.peer_by_id(link.peer_id)
        me = self.pairing.identity()
        body: dict[str, Any] = {
            "key": link.key, "what": what, "from": me.sign_public, "at": to_utc_iso(clock.now()),
        }  # fmt: skip
        body["signature"] = crypto.sign(me.sign_private, _signed_bytes(body))
        try:
            return await send(peer.url, body)
        except (LinkEnded, NotPaired):
            self._end(link.id, "them")
            raise

    async def end(self, member: Member, link_id: int, send: Send = post_link) -> None:
        """Either side ends it: her on the new Themi (the old one is told), or an admin of the
        old household."""
        row = self.db.one("SELECT * FROM migration_family_links WHERE id = ?", (link_id,))
        if row is None:
            return
        if row["side"] == "in":
            if row["member_id"] != member.id:
                raise PermissionError("Only the person who moved ends the family link here.")
            with contextlib.suppress(PairingError):  # ended here either way
                await self.ask(member, "end", send)
            self._end(link_id, "me")
            return
        if not member.is_admin:
            raise PermissionError("An admin ends a family link.")
        self._end(link_id, "me")
