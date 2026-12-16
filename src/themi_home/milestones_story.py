"""KG4: Allie's story. The keepsake page on the website: her firsts and milestones by month,
newest first, in the parents' words, with the photos they chose; a month with nothing kept
isn't shown. Never a tally: a milestone shows only which checklist it is on. No wall tile
(Michael, 2026-12-13).

A parent can make a grandparent a read-only link to the story and nothing else (no chat,
checklist or questions), listed with who has it, and revoke it. It is KB9's kind of link
(`card_links`): only the token's hash is kept. "Export as PDF" gives the story as a PDF,
with the photos that are JPEGs.

Photos stay where the parents put them: encrypted in the local database, never sent to a
model, and on no page but the story's."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from themi import clock
from themi.accounts import Child, Member
from themi.drawing.pdf import Document, jpeg_size
from themi.localtime import to_utc_iso
from themi_home.card_links import looks_like_token, new_token, token_hash
from themi_home.milestones import Entry, Milestones
from themi_home.milestones_checklists import checklists
from themi_home.milestones_visit import day_words, visit_age

MAX_PHOTO = 8 * 1024 * 1024
PNG = b"\x89PNG\r\n\x1a\n"


@dataclass(frozen=True)
class StoryEntry:
    id: int
    said: str  # the parents' words as written (the checklist's, for a mark alone)
    detail: str  # "on the 4-month checklist · Erin, Dec 13", or "a first · Erin, Dec 13"
    has_photo: bool


@dataclass(frozen=True)
class StoryMonth:
    heading: str  # "December 2026 · 4 months"
    entries: tuple[StoryEntry, ...]


@dataclass(frozen=True)
class StoryLink:
    id: int
    for_whom: str
    made_by: str
    made_on: str


def photo_mime(data: bytes) -> str | None:
    if jpeg_size(data) is not None:
        return "image/jpeg"
    if data.startswith(PNG):
        return "image/png"
    return None


class Story:
    def __init__(self, milestones: Milestones) -> None:
        self.milestones = milestones
        self.services = milestones.services
        self.store = milestones.store
        self.db = milestones.db

    # ----- the story -----------------------------------------------------------------

    def _entry(self, child: Child, entry: Entry, photos: set[int]) -> StoryEntry:
        item = checklists().item(entry.item)
        said = entry.words or (item.said(child) if item else "")
        where = f"on the {visit_age(item.age)} checklist" if item else "a first"
        by = f"{entry.by_name}, " if entry.by_name else ""
        return StoryEntry(
            entry.id, said, f"{where} · {by}{day_words(entry.seen_on)}", entry.id in photos
        )

    def months(self, viewer: Member | None, child: Child) -> list[StoryMonth]:
        """By month, newest first; `viewer` None for a link a guardian made."""
        photos = {
            r["entry_id"]
            for r in self.db.query(
                "SELECT p.entry_id FROM milestone_photos p JOIN milestones m "
                "ON m.id = p.entry_id WHERE m.child_id = ?",
                (child.id,),
            )
        }
        found = []
        for month, entries in self.milestones.by_month(viewer, child.id):
            age = child.age_words(entries[0].seen_on)
            found.append(
                StoryMonth(
                    f"{month} · {age}", tuple(self._entry(child, e, photos) for e in entries)
                )
            )
        return found

    def shown(self, child: Child, entry_id: int) -> bool:
        """Whether the entry is on her story (a link shows its photos and no others)."""
        return any(e.id == entry_id for m in self.months(None, child) for e in m.entries)

    # ----- photos --------------------------------------------------------------------

    def add_photo(self, actor: Member, entry_id: int, data: bytes) -> None:
        entry = self.milestones.get(entry_id)
        if not self.milestones.children.can_act_for(actor.id, entry.child_id):
            raise PermissionError("only a child's guardians add photos")
        if len(data) > MAX_PHOTO:
            raise ValueError("That photo is too big: 8 MB at most.")
        mime = photo_mime(data)
        if mime is None:
            raise ValueError("A photo needs to be a JPEG or a PNG.")
        sealed = self.store.cipher.encrypt(base64.b64encode(data).decode())
        self.db.execute(
            "INSERT INTO milestone_photos (entry_id, mime, data, added_by, added_at) "
            "VALUES (?, ?, ?, ?, ?) ON CONFLICT (entry_id) DO UPDATE SET mime = excluded.mime, "
            "data = excluded.data, added_by = excluded.added_by, added_at = excluded.added_at",
            (entry_id, mime, sealed, actor.id, to_utc_iso(clock.now())),
        )
        self.milestones.change(actor, entry_id, photo=f"milestone_photos/{entry_id}")

    def photo(self, entry_id: int) -> tuple[str, bytes] | None:
        row = self.db.one("SELECT mime, data FROM milestone_photos WHERE entry_id = ?", (entry_id,))
        if row is None:
            return None
        return row["mime"], base64.b64decode(self.store.cipher.decrypt(row["data"]).reveal())

    # ----- grandparent links ---------------------------------------------------------

    def make_link(self, actor: Member, child: Child, for_whom: str) -> str:
        """A new link's token (shown once; only its hash is kept)."""
        if not self.milestones.children.can_act_for(actor.id, child.id):
            raise PermissionError("only a child's guardians share the story")
        for_whom = " ".join(for_whom.split())[:60]
        if not for_whom:
            raise ValueError("Who is the link for?")
        token = new_token()
        self.db.execute(
            "INSERT INTO story_links (token_hash, child_id, for_whom, made_by, made_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (token_hash(token), child.id, for_whom, actor.id, to_utc_iso(clock.now())),
        )
        return token

    def url(self, token: str) -> str:
        return f"{self.services.site_url.rstrip('/')}/story/{token}"

    def links(self, viewer: Member, child: Child) -> list[StoryLink]:
        """Who has a link now."""
        self.milestones.require_parent(viewer, child.id)
        rows = self.db.query(
            "SELECT * FROM story_links WHERE child_id = ? AND revoked_at IS NULL ORDER BY id",
            (child.id,),
        )
        names = {m.id: m.called for m in self.store.list_members()}
        zone = self.milestones.zone()
        return [
            StoryLink(
                r["id"],
                r["for_whom"],
                names.get(r["made_by"], ""),
                day_words(datetime.fromisoformat(r["made_at"]).astimezone(zone).date()),
            )
            for r in rows
        ]

    def revoke(self, actor: Member, child: Child, link_id: int) -> None:
        self.milestones.require_parent(actor, child.id)
        self.db.execute(
            "UPDATE story_links SET revoked_at = ? WHERE id = ? AND child_id = ? "
            "AND revoked_at IS NULL",
            (to_utc_iso(clock.now()), link_id, child.id),
        )

    def live(self, token: str) -> dict[str, Any] | None:
        """The link, until it's revoked (or she's no longer in a stage the record keeps)."""
        if not looks_like_token(token):
            return None
        row = self.db.one(
            "SELECT * FROM story_links WHERE token_hash = ? AND revoked_at IS NULL",
            (token_hash(token),),
        )
        if row is None or not self.milestones.children_kept(self.store.get_child(row["child_id"])):
            return None
        return row

    # ----- the export ----------------------------------------------------------------

    def pdf(self, child: Child) -> bytes:
        doc = Document()
        doc.text(f"{child.called}'s story", size=18, bold=True)
        doc.text("Firsts and milestones, newest first", size=9.5, grey=True)
        for month in self.months(None, child):
            doc.gap(12)
            doc.text(month.heading, size=12, bold=True)
            for entry in month.entries:
                doc.gap(4)
                doc.text(entry.said, size=11)
                doc.text(entry.detail, size=9, grey=True)
                photo = self.photo(entry.id) if entry.has_photo else None
                if photo is not None and photo[0] == "image/jpeg":
                    doc.image(photo[1])
        return doc.bytes()
