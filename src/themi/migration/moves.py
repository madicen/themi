"""MG3-MG5: a member's move to another Themi, as a service (`keys.moves`).

MG3: the dry run and the bundle. MG4: bringing a bundle in. MG5: the cut-over and the
30-day hand-over:

- Starting a move cuts over once nobody's confirm is still needed: the bundle is made and
  kept for her to take to the new Themi, her old copy here is held read-only (nothing new
  reaches her but one closing message; the website shows her things but changes nothing but
  the move itself), and the old household gets one message that she has moved.
- Until 30 days pass she can cancel, and her old copy is her live account again. Then her
  own rows here and this instance's workings about her (sign-ins, linked accounts and their
  tokens, keys) are deleted, with a receipt per table.
- Both Themis keep an audit record: when, which classes, counts; never contents.
- Who may move (the plan's table and decisions): an adult starts their own. A young adult's
  move needs a guardian's confirm. A child moves only alongside a guardian who is moving to
  the same Themi, and every other guardian confirms, or the move waits. A child's profile
  stays here while a guardian of hers stays: a move never ends the other parent's link.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from themi import clock
from themi.accounts import SYSTEM, Member
from themi.accounts.models import MemberKind
from themi.channels.outbox import Priority
from themi.config import available_modules
from themi.core.services import Services
from themi.localtime import to_utc_iso
from themi.migration import ownership as own
from themi.migration.bundle import DryRun, Exporter, seal
from themi.migration.cancel import CANCELLED_KIND, CancelNotices, Undone, bundle_sha
from themi.migration.family_link import FamilyLinks
from themi.migration.importer import Importer, Report, Staged
from themi.migration.pairing import Pairing
from themi.migration.removal import remove_member, remove_rows

WINDOW = timedelta(days=30)  # the hand-over window (decided in the plan)
CLOSING_KIND = "migration.closing"  # the old chat's one closing message
MOVED_KIND = "migration.moved"  # the old household's one message
HELD_KIND = "migration.read_only"  # what a held account hears when it says something
OPEN = ("waiting", "handover")
LINK = "link"  # MG6: the choice to keep a family link


class MoveRefused(Exception):
    """Said to the person as it is."""


@dataclass(frozen=True)
class Move:
    id: int
    member_id: int | None
    member_name: str
    peer_id: int | None
    peer_name: str
    status: str
    choices: frozenset[str]
    counts: dict[str, int]
    started_by: int | None
    ends_at: datetime | None
    has_bundle: bool


def registry() -> dict[str, tuple[str, own.Owned]]:
    return own.registry(available_modules().values())


def titles() -> dict[str, str]:
    return {name: cls.title or name for name, cls in available_modules().items()}


def _move(row: dict[str, Any]) -> Move:
    return Move(
        row["id"], row["member_id"], row["member_name"], row["peer_id"], row["peer_name"],
        row["status"], frozenset(json.loads(row["choices"])), json.loads(row["counts"]),
        row["started_by"], datetime.fromisoformat(row["ends_at"]) if row["ends_at"] else None,
        row["bundle"] is not None,
    )  # fmt: skip


def audit(db: Any, direction: str, event: str, member: str, peer: str, counts: dict) -> None:
    db.execute(
        "INSERT INTO migration_audit (direction, event, member_name, peer_name, counts, at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (direction, event, member, peer, json.dumps(counts), to_utc_iso(clock.now())),
    )


class Moves:
    def __init__(self, services: Services, pairing: Pairing) -> None:
        self.services = services
        self.store = services.store
        self.db = services.store.db
        self.pairing = pairing
        self.links = FamilyLinks(pairing)  # MG6
        self.notices = CancelNotices(self.db, pairing, self.exporter)  # MG7

    def exporter(self) -> Exporter:
        return Exporter(self.store.db, self.store.cipher, registry(), titles())

    # ----- MG3: the dry run and the bundle ------------------------------------------------

    def may_start(self, member: Member) -> None:
        """Whether this member may start their own move (a child's starts with a guardian)."""
        if member.kind is MemberKind.CHILD:
            raise MoveRefused("A child's move starts with a guardian.")

    def dry_run(self, member: Member, choices: set[str]) -> DryRun:
        self.may_start(member)
        return self.exporter().dry_run(member.id, choices)

    def bundle(self, member: Member, peer_id: int, choices: set[str], link_key: str = "") -> bytes:
        """Her bundle, sealed to the paired Themi `peer_id`."""
        to = self.pairing.peer_by_id(peer_id)
        contents = self.exporter().export(member.id, choices)
        contents.manifest["to"] = to.name
        if link_key:  # MG6: the family link she keeps
            contents.manifest["family_link"] = link_key
        if member.kind is MemberKind.CHILD:  # MG5: she comes in beside this guardian
            guardian = self.db.one(
                "SELECT started_by FROM migration_moves WHERE member_id = ? AND status IN "
                "('waiting', 'handover') ORDER BY id DESC",
                (member.id,),
            )
            contents.manifest["guardian"] = guardian["started_by"] if guardian else None
        return seal(contents, self.pairing.identity(), to)

    # ----- MG5: starting, confirming, cancelling ------------------------------------------

    def get(self, move_id: int) -> Move:
        row = self.db.one("SELECT * FROM migration_moves WHERE id = ?", (move_id,))
        if row is None:
            raise MoveRefused("There's no such move.")
        return _move(row)

    def open_move(self, member_id: int) -> Move | None:
        row = self.db.one(
            "SELECT * FROM migration_moves WHERE member_id = ? AND status IN "
            "('waiting', 'handover') ORDER BY id DESC",
            (member_id,),
        )
        return _move(row) if row is not None else None

    def moves_for(self, member: Member) -> list[Move]:
        """Her own moves, and the ones waiting on her confirm as a guardian."""
        rows = self.db.query(
            "SELECT * FROM migration_moves WHERE member_id = ? OR started_by = ? OR "
            "(status = 'waiting' AND member_id IN "
            "(SELECT child_id FROM member_guardians WHERE adult_id = ?)) ORDER BY id DESC",
            (member.id, member.id, member.id),
        )
        return [_move(r) for r in rows]

    def _needs(self, move: Move) -> set[int]:
        """The guardians whose confirm is still missing."""
        if move.member_id is None:
            return set()
        member = self.store.get_member(move.member_id)
        if member.kind is MemberKind.ADULT:
            return set()
        guardians = {g.id for g in self.store.guardians(member.id)}
        confirmed = {
            r["guardian_id"]
            for r in self.db.query(
                "SELECT guardian_id FROM migration_confirms WHERE move_id = ?", (move.id,)
            )
        }
        if member.kind is MemberKind.YOUNG_ADULT:  # one guardian's confirm
            return set() if confirmed & guardians or not guardians else guardians
        return guardians - confirmed  # a child: every guardian

    async def start(self, actor: Member, member: Member, peer_id: int, choices: set[str]) -> Move:
        peer = self.pairing.peer_by_id(peer_id)
        if self.open_move(member.id) is not None:
            raise MoveRefused(f"{member.name}'s move has already started.")
        if member.kind is MemberKind.ADULT and actor.id != member.id:
            raise MoveRefused("Only they can start their own move.")
        guardian = self.store.can_act_for(actor.id, member.id)
        if member.kind is not MemberKind.ADULT and actor.id != member.id and not guardian:
            raise MoveRefused("Only a child's guardians can start the move.")
        if member.kind is MemberKind.CHILD:
            mine = self.open_move(actor.id)
            if mine is None or mine.peer_id != peer_id:
                raise MoveRefused(
                    f"A child moves only alongside a guardian: start your own move to "
                    f"{peer.name} first."
                )
        new_id = self.db.execute(
            "INSERT INTO migration_moves (member_id, member_name, peer_id, peer_name, status, "
            "choices, started_by, started_at) VALUES (?, ?, ?, ?, 'waiting', ?, ?, ?)",
            (member.id, member.name, peer.id, peer.name, json.dumps(sorted(choices)), actor.id,
             to_utc_iso(clock.now())),
        )  # fmt: skip
        if actor.id != member.id:  # a guardian who starts it has confirmed it
            self._confirmed(new_id, actor.id)
        return await self._maybe_cut_over(self.get(new_id))

    def _confirmed(self, move_id: int, guardian_id: int) -> None:
        self.db.execute(
            "INSERT OR IGNORE INTO migration_confirms (move_id, guardian_id, confirmed_at) "
            "VALUES (?, ?, ?)",
            (move_id, guardian_id, to_utc_iso(clock.now())),
        )

    async def confirm(self, guardian: Member, move_id: int) -> Move:
        move = self.get(move_id)
        if move.status != "waiting" or move.member_id is None:
            raise MoveRefused("That move isn't waiting for anyone.")
        if not self.store.can_act_for(guardian.id, move.member_id):
            raise MoveRefused("Only a child's guardians confirm the move.")
        self._confirmed(move_id, guardian.id)
        return await self._maybe_cut_over(self.get(move_id))

    async def _maybe_cut_over(self, move: Move) -> Move:
        if self._needs(move) or move.member_id is None:
            return move  # it waits
        member = self.store.get_member(move.member_id)
        assert move.peer_id is not None
        report = self.exporter().dry_run(member.id, set(move.choices))
        counts = {c.name: c.rows for c in report.goes}
        key = ""
        if LINK in move.choices and not member.is_child:  # MG6: she keeps a family link
            key = self.links.open_out(move.id, move.peer_id, member.id, member.name)
        data = self.bundle(member, move.peer_id, set(move.choices), key)
        now = clock.now()
        self.db.execute(
            "UPDATE migration_moves SET status = 'handover', counts = ?, bundle = ?, "
            "handover_at = ?, ends_at = ? WHERE id = ?",
            (json.dumps(counts), data, to_utc_iso(now), to_utc_iso(now + WINDOW), move.id),
        )
        self.store.hold_member(member.id, now + WINDOW)  # MG8: the household's lists drop her
        audit(self.db, "out", "moved", member.name, move.peer_name, counts)
        moved = self.get(move.id)
        await self._tell(member, moved)
        return moved

    async def _tell(self, member: Member, move: Move) -> None:
        outbox = self.services.outbox
        until = self._day(move.ends_at)
        if not member.is_child:
            await outbox.send(
                member,
                f"Your account has moved to {move.peer_name}. Talk to me there from now on; "
                f"this chat is closed. Your old copy here stays, read-only, until {until} in "
                "case you change your mind, then it's deleted.",
                priority=Priority.NORMAL,
                kind=CLOSING_KIND,
                dedupe_key=f"migration-closing:{move.id}",
            )
        for other in self.store.list_members():
            if other.id == member.id or other.is_child or other.kind is MemberKind.YOUNG_ADULT:
                continue
            if (mine := self.open_move(other.id)) is not None and mine.status == "handover":
                continue  # moving too
            await outbox.send(
                other,
                f"{member.name} has moved to another Themi.",
                priority=Priority.LOW,
                kind=MOVED_KIND,
                dedupe_key=f"migration-moved:{move.id}:{other.id}",
            )

    def _day(self, at: datetime | None) -> str:
        if at is None:
            return ""
        family = self.store.get_family()
        from zoneinfo import ZoneInfo

        local = at.astimezone(ZoneInfo(family.timezone if family else "UTC"))
        return f"{local:%A} {local.day} {local:%B}"

    def cancel(self, actor: Member, move_id: int) -> Move:
        """Within the window: the old copy is her live account again. MG7: the new Themi is
        told (`notices.send_due` sends it), and a child moving alongside her guardian has her
        move cancelled with theirs, her notice first."""
        move = self.get(move_id)
        if move.status not in OPEN or move.member_id is None:
            raise MoveRefused("That move can't be cancelled now.")
        allowed = actor.id in (move.member_id, move.started_by) or self.store.can_act_for(
            actor.id, move.member_id
        )
        if not allowed:
            raise MoveRefused("Only they, or their guardian, can cancel it.")
        for row in self.db.query(
            "SELECT m.id FROM migration_moves m JOIN members c ON c.id = m.member_id WHERE "
            "c.kind = 'child' AND m.started_by = ? AND m.peer_id IS ? AND m.status IN "
            "('waiting', 'handover') AND m.id != ? ORDER BY m.id",
            (move.member_id, move.peer_id, move.id),
        ):
            self._cancel(self.get(row["id"]))
        self._cancel(move)
        return self.get(move_id)

    def _cancel(self, move: Move) -> None:
        kept = self.db.scalar("SELECT bundle FROM migration_moves WHERE id = ?", (move.id,))
        if move.status == "handover" and move.peer_id is not None and kept is not None:
            self.notices.queue(move.id, move.peer_id, bundle_sha(bytes(kept)))
        now = to_utc_iso(clock.now())
        self.db.execute(
            "UPDATE migration_family_links SET ended_at = ?, ended_by = 'me' WHERE side = "
            "'out' AND move_id = ? AND ended_at IS NULL",
            (now, move.id),
        )
        self.db.execute(
            "UPDATE migration_moves SET status = 'cancelled', bundle = NULL, cancelled_at = ? "
            "WHERE id = ?",
            (now, move.id),
        )
        if move.member_id is not None:  # MG8: back in the household's lists
            self.store.hold_member(move.member_id, None)
        audit(self.db, "out", "cancelled", move.member_name, move.peer_name, {})

    async def tell_cancelled(self, undone: Undone) -> None:
        """MG7, on the new Themi: its admins hear once that a move here was called off."""
        what = (
            "the copy brought in here is removed."
            if undone.found == "applied"
            else "its bundle waiting here is dropped."
        )
        for admin in self.store.list_members():
            if not admin.is_admin:
                continue
            await self.services.outbox.send(
                admin,
                f"{undone.member_name}'s move was cancelled on {undone.peer_name}: {what}",
                priority=Priority.LOW,
                kind=CANCELLED_KIND,
                dedupe_key=f"migration-cancelled:{undone.member_name}:{undone.peer_name}:"
                f"{admin.id}",
            )

    def bundle_of(self, actor: Member, move_id: int) -> bytes:
        row = self.db.one("SELECT * FROM migration_moves WHERE id = ?", (move_id,))
        if row is None or row["bundle"] is None or row["status"] != "handover":
            raise MoveRefused("That bundle isn't here any more.")
        if actor.id not in (row["member_id"], row["started_by"]):
            raise MoveRefused("Only they can take their bundle.")
        return bytes(row["bundle"])

    # ----- the hold -----------------------------------------------------------------------

    def hold(self, member: Member, what: str) -> str | None:
        """MG5: a reason while her account's old copy is held, or None."""
        move = self.open_move(member.id)
        if move is None or move.status != "handover":
            return None
        if what in (CLOSING_KIND, HELD_KIND) or what in ("web:/logout",):
            return None
        if what.startswith("web:/migration/move"):
            return None  # the move itself: cancel, or take the bundle again
        return (
            f"This account has moved to {move.peer_name}: this copy is read-only until "
            f"{self._day(move.ends_at)}."
        )

    async def held_reply(self, member: Member, reason: str) -> None:
        move = self.open_move(member.id)
        where = move.peer_name if move is not None else "the new Themi"
        await self.services.outbox.send(
            member,
            f"{reason} Talk to me on {where}.",
            priority=Priority.REPLY,
            kind=HELD_KIND,
            dedupe_key=f"migration-held:{member.id}:{clock.now().date().isoformat()}",
        )

    # ----- the purge ----------------------------------------------------------------------

    async def purge_due(self) -> None:
        """The job: hand-overs past their 30 days are purged."""
        now = to_utc_iso(clock.now())
        for row in self.db.query(
            "SELECT id FROM migration_moves WHERE status = 'handover' AND ends_at <= ?", (now,)
        ):
            self.purge(row["id"])

    def purge(self, move_id: int) -> dict[str, int]:
        move = self.get(move_id)
        if move.status != "handover" or move.member_id is None:
            raise MoveRefused("That move isn't in its hand-over.")
        member_id = move.member_id
        member = self.store.get_member(member_id)
        deleted = remove_rows(self.db, self.exporter(), member_id)
        stays = member.is_child and any(  # a guardian of hers stays here: her profile stays
            self.open_move(g.id) is None for g in self.store.guardians(member_id)
        )
        if stays:  # MG8: her profile is kept by the guardian who stays, so she's back
            self.store.hold_member(member_id, None)
        else:
            remove_member(self.db, member_id, move.member_name)
            deleted["members"] = 1
        now = to_utc_iso(clock.now())
        for table, rows in deleted.items():
            self.db.execute(
                "INSERT OR REPLACE INTO migration_receipts (move_id, table_name, rows, "
                "deleted_at) VALUES (?, ?, ?, ?)",
                (move_id, table, rows, now),
            )
        self.db.execute(
            "UPDATE migration_moves SET status = 'purged', bundle = NULL, purged_at = ? "
            "WHERE id = ?",
            (now, move_id),
        )
        audit(self.db, "out", "purged", move.member_name, move.peer_name, deleted)
        return deleted

    def receipts(self, move_id: int) -> dict[str, int]:
        return {
            r["table_name"]: r["rows"]
            for r in self.db.query(
                "SELECT table_name, rows FROM migration_receipts WHERE move_id = ?", (move_id,)
            )
        }

    # ----- MG4: bringing an account in ----------------------------------------------------

    def importer(self) -> Importer:
        return Importer(self.store.db, self.store.cipher, self.pairing, registry())

    def receive(self, admin: Member, data: bytes) -> Staged:
        if not admin.is_admin:
            raise MoveRefused("An admin brings an account in.")
        return self.importer().receive(data)

    def bring_in(self, admin: Member, import_id: int) -> tuple[int, Report, str]:
        """Her account in; returns her new id, what landed, and (MG5) her invite code for
        this Themi's bot ("" for a child, who has no chat)."""
        if not admin.is_admin:
            raise MoveRefused("An admin brings an account in.")
        member_id, report = self.importer().apply(import_id)
        member = self.store.get_member(member_id)
        code = "" if member.is_child else self.store.create_invite(SYSTEM, member_id)
        return member_id, report, code

    def staged(self) -> list[Staged]:
        importer = self.importer()
        return [
            importer.staged(r["id"])
            for r in self.store.db.query(
                "SELECT id FROM migration_imports WHERE cancelled_at IS NULL ORDER BY id DESC"
            )
        ]
