"""The mail hub as a module (IN3b), and mail over IMAP: iCloud, Fastmail and Yahoo (IN8a, IN8b),
and any other service, by the servers its owner types in (IN8c). The hub
has no switch: it's on whenever a mail service is, and the email features require it instead of
any one service."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
from typing import ClassVar

from pydantic import field_validator

from themi.accounts import InvalidValue
from themi.accounts.connections import (
    FASTMAIL,
    ICLOUD,
    OTHER_MAIL,
    YAHOO,
    Connections,
    NoAnswer,
    Try,
    WrongPassword,
    lost_words,
)
from themi.accounts.household import HouseholdSettings
from themi.accounts.moving import AccountMoves, UrgentSenders
from themi.accounts.setting import setting
from themi.mail import AccessLost, MailError, MailHub, install_actions
from themi.mail.imap import AtHome, ImapService, NotTrusted, Reach, Servers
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
        ctx.get(AccountMoves).can_move("mail", UrgentSenders(s.store))  # IN14


# From each company's own help pages (the Themi Mail Plan, "IMAP and SMTP")
SERVERS = (
    (ICLOUD, Servers("imap.mail.me.com", "smtp.mail.me.com", smtp_port=587), True),
    (FASTMAIL, Servers("imap.fastmail.com", "smtp.fastmail.com"), False),
    (YAHOO, Servers("imap.mail.yahoo.com", "smtp.mail.yahoo.com"), False),
)


AT_HOME = (
    "{server} is on your home network. If that's right, an admin can allow it first: Settings, "
    "Mail servers at home."
)
NOT_TRUSTED = (
    "{server} couldn't show that it's really that server (its certificate isn't one Themi "
    "trusts), so nothing was sent to it."
)


class HomeMailSettings(HouseholdSettings):
    """IN8c: an admin's yes to a mail server inside the house."""

    module: ClassVar[str] = "imap_mail"
    row_title: ClassVar[str] = "Mail servers at home"
    servers_at_home: tuple[str, ...] = setting(
        (), "Mail servers at home",
        "One per line, by name. Themi doesn't connect to any other mail server on your network.",
    )  # fmt: skip

    def said(self) -> str:
        return ", ".join(self.servers_at_home) or "None"

    @field_validator("servers_at_home")
    @classmethod
    def _names(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(s.strip().lower().rstrip(".") for s in value if s.strip())


def tries(mail: ImapService) -> Try:
    async def tried(address: str, password: Secret, _: Mapping[str, str]) -> None:
        try:
            await mail.try_password(address, password)
        except AccessLost:
            raise WrongPassword from None
        except MailError:
            raise NoAnswer from None

    return tried


def tries_typed(mail: ImapService) -> Try:
    """Both servers: a wrong one for sending would only be found out by the first reply."""

    async def tried(address: str, password: Secret, typed: Mapping[str, str]) -> Mapping[str, str]:
        servers = Servers.read(typed)
        server = servers.imap
        try:
            archives = await mail.try_password(address, password, servers)
            server = servers.smtp
            await mail.try_sending(address, password, servers)
        except AtHome:
            raise InvalidValue(AT_HOME.format(server=server)) from None
        except NotTrusted:
            raise InvalidValue(NOT_TRUSTED.format(server=server)) from None
        except AccessLost:
            if server == servers.imap:
                raise WrongPassword from None
            raise InvalidValue(f"{server} takes no mail from that address and password.") from None
        except MailError:
            raise InvalidValue(
                f"{server} didn't answer, so nothing was saved. Is it the right name and port?"
            ) from None
        return {
            "imap": servers.imap,
            "imap_port": str(servers.imap_port),
            "smtp": servers.smtp,
            "smtp_port": str(servers.smtp_port),
            "archives": "yes" if archives else "no",
        }

    return tried


class ImapMailModule(Module):
    """Mail at the services that give out app passwords, read over IMAP."""

    name = "imap_mail"
    title = "iCloud, Fastmail, Yahoo and other mail"
    group = SERVICES
    icon = icons.MAIL
    summary = "Reads each linked inbox every few minutes, for the email features."
    outside = Outside(
        "Apple, Fastmail, Yahoo or another mail service, for the mail people link there"
    )
    kind = "connector"
    aliases = ("imap", "apple mail", "icloud", "fastmail", "yahoo")
    requires = ("mail",)
    provides = "mail"
    household = HomeMailSettings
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
        reach = Reach(lambda: store.household(HomeMailSettings).servers_at_home)
        other = ImapService(
            OTHER_MAIL.name, "the mail server", lost_words(OTHER_MAIL), None, store.refresh_token,
            reach=reach,
        )  # fmt: skip
        hub.register(other)
        connections.offer(OTHER_MAIL, "mail", tries_typed(other))
        found.append(other)

        async def poll() -> int:
            new = 0
            for mail in found:
                try:
                    new += await hub.poll_all(mail.name)
                finally:
                    await mail.rest()
            return new

        ctx.periodic("imap.poll", timedelta(minutes=1), poll)
