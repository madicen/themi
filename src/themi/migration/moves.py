"""MG3-MG5: a member's move to another Themi, as a service (`keys.moves`).

MG3: the dry run and the bundle. MG4 and MG5 add the import, cut-over and hand-over.
"""

from __future__ import annotations

from themi.accounts import Member
from themi.accounts.models import MemberKind
from themi.config import available_modules
from themi.core.services import Services
from themi.migration import ownership as own
from themi.migration.bundle import DryRun, Exporter, seal
from themi.migration.importer import Importer, Report, Staged
from themi.migration.pairing import Pairing


class MoveRefused(Exception):
    """Said to the person as it is."""


def registry() -> dict[str, tuple[str, own.Owned]]:
    return own.registry(available_modules().values())


def titles() -> dict[str, str]:
    return {name: cls.title or name for name, cls in available_modules().items()}


class Moves:
    def __init__(self, services: Services, pairing: Pairing) -> None:
        self.services = services
        self.store = services.store
        self.pairing = pairing

    def exporter(self) -> Exporter:
        return Exporter(self.store.db, self.store.cipher, registry(), titles())

    def may_start(self, member: Member) -> None:
        """MG3: an adult starts their own move. A young adult's needs a guardian (MG5), and
        a child moves only alongside a guardian (MG5)."""
        if member.kind is not MemberKind.ADULT:
            raise MoveRefused("A young adult's or a child's move starts with a guardian.")

    def dry_run(self, member: Member, choices: set[str]) -> DryRun:
        self.may_start(member)
        return self.exporter().dry_run(member.id, choices)

    def bundle(self, member: Member, peer_id: int, choices: set[str]) -> bytes:
        """Her bundle, sealed to the paired Themi `peer_id`."""
        self.may_start(member)
        to = self.pairing.peer_by_id(peer_id)
        contents = self.exporter().export(member.id, choices)
        contents.manifest["to"] = to.name
        return seal(contents, self.pairing.identity(), to)

    # ----- MG4: bringing an account in ----------------------------------------------------

    def importer(self) -> Importer:
        return Importer(self.store.db, self.store.cipher, self.pairing, registry())

    def receive(self, admin: Member, data: bytes) -> Staged:
        if not admin.is_admin:
            raise MoveRefused("An admin brings an account in.")
        return self.importer().receive(data)

    def bring_in(self, admin: Member, import_id: int) -> tuple[int, Report]:
        if not admin.is_admin:
            raise MoveRefused("An admin brings an account in.")
        return self.importer().apply(import_id)

    def staged(self) -> list[Staged]:
        importer = self.importer()
        return [
            importer.staged(r["id"])
            for r in self.store.db.query("SELECT id FROM migration_imports ORDER BY id DESC")
        ]
