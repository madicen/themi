"""The mail hub as a module (IN3b), and mail at iCloud, Fastmail and Yahoo (IN8a, IN8b). The hub
has no switch: it's on whenever a mail service is, and the email features require it instead of
any one service."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import timedelta

from themi.accounts.connections import (
    FASTMAIL,
    ICLOUD,
    YAHOO,
    Connections,
    NoAnswer,
    WrongPassword,
    lost_words,
)
from themi.mail import AccessLost, MailError, MailHub, install_actions
from themi.mail.imap import ImapService, Servers
from themi.modules import STAYS_HOME, Module, ModuleContext, Outside, icons
from themi.modules.groups import BEHIND_THE_SCENES, SERVICES
from themi.storage.secrets import Secret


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


# From each company's own help pages (the Themi Mail Plan, "IMAP and SMTP")
SERVERS = (
    (ICLOUD, Servers("imap.mail.me.com", "smtp.mail.me.com", smtp_port=587), True),
    (FASTMAIL, Servers("imap.fastmail.com", "smtp.fastmail.com"), False),
    (YAHOO, Servers("imap.mail.yahoo.com", "smtp.mail.yahoo.com"), False),
)


def tries(mail: ImapService) -> Callable[[str, Secret], Awaitable[None]]:
    async def tried(address: str, password: Secret) -> None:
        try:
            await mail.try_password(address, password)
        except AccessLost:
            raise WrongPassword from None
        except MailError:
            raise NoAnswer from None

    return tried


class ImapMailModule(Module):
    """Mail at the services that give out app passwords, read over IMAP."""

    name = "imap_mail"
    title = "iCloud, Fastmail and Yahoo mail"
    group = SERVICES
    icon = icons.MAIL
    summary = "Reads each linked inbox every few minutes, for the email features."
    outside = Outside("Apple, Fastmail or Yahoo, for the mail people link there")
    kind = "connector"
    aliases = ("imap", "apple mail", "icloud", "fastmail", "yahoo")
    requires = ("mail",)
    provides = "mail"
    website = "Each person adds their account on Accounts (/accounts), with an app password."

    def install(self, ctx: ModuleContext) -> None:
        hub, store = ctx.get(MailHub), ctx.services.store
        connections = ctx.get(Connections)
        found: list[ImapService] = []
        for service, servers, short_name in SERVERS:
            mail = ImapService(
                service.name, service.title, lost_words(service), servers, store.refresh_token,
                short_name=short_name,
            )  # fmt: skip
            hub.register(mail)
            connections.offer(service, "mail", tries(mail))
            found.append(mail)

        async def poll() -> int:
            new = 0
            for mail in found:
                try:
                    new += await hub.poll_all(mail.name)
                finally:
                    await mail.rest()
            return new

        ctx.periodic("imap.poll", timedelta(minutes=1), poll)
