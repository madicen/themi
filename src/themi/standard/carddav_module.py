"""Contacts at Fastmail and other services with CardDAV, as a module (IN13)."""

from __future__ import annotations

import logging
from collections.abc import Mapping

from themi.accounts.connections import (
    FASTMAIL,
    OTHER_CALENDAR,
    Connections,
    NoAnswer,
    Service,
    Try,
    WrongPassword,
)
from themi.calendars.caldav import typed_address
from themi.contacts import AccessLost, AccountContacts, Contacts, ContactsError
from themi.contacts.carddav import CardDavContacts, NoContacts
from themi.modules import Module, ModuleContext, Outside, icons
from themi.modules.groups import SERVICES
from themi.public import Public, resolve
from themi.standard.calendar_modules import or_at_home
from themi.storage.secrets import Secret

log = logging.getLogger(__name__)


def tries_contacts(service: Service, contacts: CardDavContacts) -> Try:
    """Beside the calendars at the same account: a service with no contacts, or a password that
    doesn't open them, is no reason to refuse the rest."""

    async def tried(address: str, password: Secret, typed: Mapping[str, str]) -> Mapping[str, str]:
        kept: dict[str, str] = {}
        if not contacts.start:
            kept["calendars"] = typed_address(typed.get("calendars", ""))
            if name := typed.get("name", "").strip():
                kept["name"] = name
        try:
            await contacts.try_password(
                address, password, kept.get("calendars", ""), kept.get("name", "")
            )
        except (AccessLost, NoContacts):
            raise WrongPassword from None
        except ContactsError as exc:
            log.info("Contacts at %s weren't found (%s)", service.name, exc)
            if service.asks:
                raise WrongPassword from None
            raise NoAnswer from None
        return kept

    return tried


class CardDavModule(Module):
    """IN13: contacts at Fastmail, and beside the calendars of any other service."""

    name = "carddav"
    title = "Fastmail and other contacts"
    group = SERVICES
    icon = icons.CONTACT_CLOUD
    summary = "Looks someone up in your own contacts at Fastmail and other CardDAV services."
    outside = Outside("Fastmail or another service, for the accounts people add there")
    kind = "connector"
    aliases = ("carddav", "fastmail", "nextcloud")
    requires = ("caldav", "contact_books")  # the same accounts, and an admin's yes to one at home
    provides = "contact_books"
    website = "Each person lets Themi look in their contacts on Accounts, under that account."

    def __init__(self, public: Public | None = None) -> None:
        self.public = public  # the fake's, in tests

    def install(self, ctx: ModuleContext) -> None:
        store, connections = ctx.services.store, ctx.get(Connections)
        public = or_at_home(store, self.public)
        for service, contacts in (
            (FASTMAIL, CardDavContacts(
                store.refresh_token, self.public or Public(resolve),
                "https://carddav.fastmail.com/", "fastmail.com",
            )),
            (OTHER_CALENDAR, CardDavContacts(store.refresh_token, public)),
        ):  # fmt: skip
            connections.offer(service, "contacts", tries_contacts(service, contacts))
            title = f"{service.title} contacts" if contacts.start else "contacts"
            ctx.get(Contacts).register(
                AccountContacts(store, service.name, title, contacts.search, connections.lost)
            )
