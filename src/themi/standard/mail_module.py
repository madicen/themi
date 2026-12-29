"""IN3b: the mail hub as a module. It has no switch: it's on whenever a mail service (Gmail)
is, and the email features require it instead of any one service."""

from __future__ import annotations

from themi.mail import MailHub, install_actions
from themi.modules import STAYS_HOME, Module, ModuleContext, icons
from themi.modules.groups import BEHIND_THE_SCENES


class MailModule(Module):
    name = "mail"
    title = "Mail"
    group = BEHIND_THE_SCENES
    icon = icons.MAIL
    summary = "Keeps what the mail services read, for the email features."
    outside = STAYS_HOME

    def install(self, ctx: ModuleContext) -> None:
        s = ctx.services
        install_actions(s.autonomy.executors, ctx.provide(MailHub(s.store, s.outbox)))
