"""IN17a: the module that reads the household's machines through its own Home Assistant.

It brings the same chores the makers' own links do (`machine_chores`), for a household with none
of those. What it reads is the washer, dryer, dishwasher and vacuum. Presence, motion and sleep
are never offered: each says something about a person, and would need its own plan.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from themi import clock
from themi.channels.kinds import MessageKind
from themi.channels.outbox import Priority
from themi.migration import ownership as own
from themi.modules import (
    AccountNeed,
    Module,
    ModuleContext,
    ModuleSetup,
    Outside,
    Said,
    icons,
)
from themi_home import machine_chores
from themi_home.connectors.homeassistant import HomeAssistantAccount, HomeAssistantWatcher
from themi_home.connectors.homeassistant.link import Connect
from themi_home.connectors.homeassistant.wire import open_wire
from themi_home.groups import HOME
from themi_home.home_modules import machines_row
from themi_home.machines import machines_of

KIND = "home_assistant"


class HomeAssistantModule(Module):
    """IN17a: machines read through Home Assistant."""

    name = "home_assistant"
    title = "Home Assistant"
    group = HOME
    icon = icons.HOME_ASSISTANT
    summary = "Reads the washer, dryer, dishwasher and robot vacuum from your Home Assistant."
    outside = Outside("the Home Assistant at the address you give it", "address")
    sample = (
        Said("The washer finished at 11:20 am. Into the dryer now, or later?"),
        Said("moved it", me=True),
    )
    cost = "Free"
    kind = "connector"
    website = "An admin links Home Assistant, and chooses its machines, on Accounts (/accounts)."
    needs_accounts = AccountNeed(
        "Home Assistant", "/accounts", "an admin", "SELECT 1 FROM home_assistant"
    )
    actions = ("dishwasher_done", "vacuum_home", "vacuum_done")
    on_shared_screens = actions  # CH4
    requires = ("tasks",)
    optional = ("home_connect", "roborock", "thinq")  # their chores are used, when they're on
    message_kinds = (
        MessageKind("laundry", "capacity", held_by=("laundry", "burnout", "trip")),
        MessageKind("vacuum", "capacity", held_by=("vacuum", "burnout", "trip")),
        MessageKind(KIND, "neither"),  # the token, or an entity that's gone: to the admins
    )
    migrations = Path(__file__).parent / "home_assistant_schema"
    ownership = own.tables(
        {
            "home_assistant": own.HOUSEHOLD,
            "home_assistant_machines": own.HOUSEHOLD,
            "home_assistant_entities": own.HOUSEHOLD,
            "home_assistant_words": own.HOUSEHOLD,
        }
    )

    def __init__(self, connect: Connect) -> None:
        self.connect = connect

    @classmethod
    def build(cls, setup: ModuleSetup) -> Module | None:
        return cls(open_wire)

    def install(self, ctx: ModuleContext) -> None:
        from themi_home.web import home_assistant_pages

        s = ctx.services

        async def tell_admins(text: str, about: str) -> None:
            for member in s.store.list_members():
                if member.is_admin:
                    await s.outbox.send(
                        member,
                        text,
                        priority=Priority.NORMAL,
                        kind=KIND,
                        dedupe_key=f"home-assistant-{about}-{clock.now().date().isoformat()}",
                    )

        account = HomeAssistantAccount(s.store.db, s.store.cipher, self.connect)
        watcher = ctx.provide(HomeAssistantWatcher(s.store, account, machines_of(s), tell_admins))
        machine_chores.laundry(ctx)
        machine_chores.dishwasher(ctx)
        machine_chores.vacuum(ctx)
        ctx.on_shutdown("home_assistant", watcher.close)
        ctx.periodic("devices.home_assistant", timedelta(minutes=1), watcher.poll)
        ctx.accounts_section(
            "accounts/home_assistant.html",
            55,
            values=home_assistant_pages.values(s),
            routes=home_assistant_pages.routes,
            household=True,
            problems=home_assistant_pages.problems(s),
        )
        machines_row(ctx)
