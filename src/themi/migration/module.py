"""MG1-MG7: the Account migration module: pairing with another Themi, and (MG3 on) moving a
member's account to it."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from themi.channels.kinds import MessageKind
from themi.core import keys
from themi.migration import ownership as own
from themi.modules import ModuleContext, Outside, icons
from themi.modules.base import Module
from themi.modules.groups import ADMIN_PAGES, BEHIND_THE_SCENES, SETUP_PAGES
from themi.modules.web import MenuEntry

NAME = "account_migration"


class AccountMigrationModule(Module):
    """Moving a member's account to another Themi, and pairing the two first."""

    name = NAME
    title = "Account migration"
    group = BEHIND_THE_SCENES
    icon = icons.MOVE
    summary = (
        "Move someone's account to another Themi: what's theirs goes, what the household "
        "owns stays."
    )
    outside = Outside("the other Themi", "part", "moving an account to it")
    aliases = ("move out", "moving", "pairing", "migrate", "transfer account")
    # MG5: the old chat's closing line, the old household's one message, a held account's
    # answer: none says anything about energy
    # MG7: the new Themi's admins hear of a cancel
    message_kinds = (
        MessageKind("migration.closing", "neither", private=True),
        MessageKind("migration.moved", "neither", private=True),
        MessageKind("migration.read_only", "neither", private=True),
        MessageKind("migration.cancelled", "neither", private=True),
    )
    migrations = Path(__file__).parent / "schema"
    ownership = own.tables(
        {
            "migration_identity": own.HOUSEHOLD,
            "migration_codes": own.HOUSEHOLD,
            "migration_peers": own.HOUSEHOLD,
            "migration_imports": own.HOUSEHOLD,  # MG4: bundles received here
            "migration_aliases": own.HOUSEHOLD,
            "migration_moves": own.HOUSEHOLD,  # MG5: the record of who moved, kept here
            "migration_confirms": own.HOUSEHOLD,
            "migration_receipts": own.HOUSEHOLD,
            "migration_audit": own.HOUSEHOLD,
            "migration_family_links": own.HOUSEHOLD,  # MG6
            "migration_notices": own.HOUSEHOLD,  # MG7
            "migration_cancelled": own.HOUSEHOLD,
            "migration_undo_receipts": own.HOUSEHOLD,
        }
    )

    def install(self, ctx: ModuleContext) -> None:
        from themi.migration import pages
        from themi.migration.pairing import Pairing

        services = ctx.services
        family = services.store.get_family()
        name = family.name if family is not None and family.name else "Themi"
        from themi.migration.moves import Moves

        pairing = ctx.provide(
            Pairing(
                services.store.db,
                services.store.cipher,
                name,
                services.site_url,
                home=services.router.home,  # TP3
            )
        )
        moves = ctx.provide(Moves(services, pairing))  # MG3
        ctx.provide(moves.links)  # MG6
        services.account_holds.append(moves.hold)  # MG5: her old copy, read-only
        services.held_replies.append(moves.held_reply)
        services.outbox.holds.append(moves.hold)
        ctx.periodic("migration.purge", timedelta(hours=6), moves.purge_due)
        ctx.periodic("migration.notices", timedelta(minutes=15), moves.notices.send_due)  # MG7
        ctx.web(
            pages.routes,
            MenuEntry(
                pages.PAGE,
                "Account migration",
                "Pair with another Themi, and move an account to it.",
                40,
                icons.MOVE,
                admin_only=True,
                heading=ADMIN_PAGES,
            ),
            MenuEntry(
                pages.FAMILY,
                "Old household",
                "The family link you kept after moving: their calendar and contacts.",
                80,
                icons.LINK,
                heading=SETUP_PAGES,
                shown=lambda member: moves.links.hers(member) is not None,  # MG9
            ),
            MenuEntry(
                pages.MOVE,
                "Move my account",
                "Move your account to another Themi: see what goes and what stays first.",
                70,
                icons.MOVE,
                heading=SETUP_PAGES,
            ),
        )


__all__ = ["NAME", "AccountMigrationModule", "keys"]
