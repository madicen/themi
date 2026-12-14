"""MG1-MG6: the Account migration module: pairing with another Themi, and (MG3 on) moving a
member's account to it."""

from __future__ import annotations

from pathlib import Path

from themi.core import keys
from themi.migration import ownership as own
from themi.modules import ModuleContext
from themi.modules.base import Module
from themi.modules.groups import BEHIND_THE_SCENES
from themi.modules.web import MenuEntry

NAME = "account_migration"


class AccountMigrationModule(Module):
    """Moving a member's account to another Themi, and pairing the two first."""

    name = NAME
    title = "Account migration"
    group = BEHIND_THE_SCENES
    summary = (
        "Move someone's account to another Themi: what's theirs goes, what the household "
        "owns stays."
    )
    aliases = ("move out", "moving", "pairing", "migrate", "transfer account")
    migrations = Path(__file__).parent / "schema"
    ownership = own.tables(
        {
            "migration_identity": own.HOUSEHOLD,
            "migration_codes": own.HOUSEHOLD,
            "migration_peers": own.HOUSEHOLD,
            "migration_imports": own.HOUSEHOLD,  # MG4: bundles received here
            "migration_aliases": own.HOUSEHOLD,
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
            Pairing(services.store.db, services.store.cipher, name, services.site_url)
        )
        ctx.provide(Moves(services, pairing))  # MG3
        ctx.web(
            pages.routes,
            MenuEntry(
                pages.PAGE,
                "Account migration",
                "Pair with another Themi, and move an account to it.",
                "Admin",
                60,
            ),
            MenuEntry(
                pages.MOVE,
                "Move my account",
                "Move your account to another Themi: see what goes and what stays first.",
                "You",
                90,
            ),
        )


__all__ = ["NAME", "AccountMigrationModule", "keys"]
