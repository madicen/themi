"""A member's own Google contacts, read-only, as one source of contacts (F66g, IN13).

Each member chooses for themselves ("Read my contacts", off by default). Only then is Google asked
for `contacts.readonly` when they link (or link again).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from pydantic import Field

from themi.accounts import AccountStore, Member
from themi.accounts.preferences import Preferences
from themi.contacts import Contact, ContactBook, Contacts, ContactsError
from themi.modules import Module, ModuleContext, ModuleSetup, Outside, icons
from themi.modules.groups import SERVICES
from themi_google.connectors.google import GoogleAccounts, ScopeNeed
from themi_google.connectors.google.accounts import SERVICE
from themi_google.connectors.google.oauth import CONTACTS_SCOPE
from themi_google.connectors.gpeople import PeopleClient, PeopleError
from themi_google.google_settings import GoogleSettings

OFF_TEXT = (
    "{name} hasn't turned on Read my contacts. It's their own choice: My settings, under "
    "Contacts, then link their Google account again on Accounts. Say so plainly; never "
    "guess a number."
)
UNLINKED_TEXT = (
    "{name}'s Google account doesn't allow contacts yet: they link it again on Accounts "
    "(the page says Link again for your contacts). Say so; never guess a number."
)


class ContactsPreferences(Preferences):
    """F66g: whether Themi may read this member's own Google contacts."""

    module: ClassVar[str] = "contacts"  # where it was before IN13; what's saved is there
    row: ClassVar[str] = "contacts"
    row_title: ClassVar[str] = "Contacts"
    read_contacts: bool = Field(
        False,
        title="Read my contacts",
        description=(
            "Lets Themi look up a phone number, email or birthday in your own Google "
            "contacts, only when you ask. Then link your Google account again on Accounts. "
            "Nothing is ever changed in them, and nobody else's are read."
        ),
    )

    def said(self) -> str:
        return "Themi may look up my contacts" if self.read_contacts else "Not read"


@dataclass(frozen=True)
class _GoogleBook:
    client: PeopleClient
    title: str = "Google contacts"

    async def search(self, query: str) -> list[Contact]:
        try:
            return await self.client.search(query)
        except PeopleError as exc:
            raise ContactsError(str(exc)) from exc


class GoogleContacts:
    name = "google"

    def __init__(self, store: AccountStore, google: GoogleAccounts, base_url: str) -> None:
        self.store = store
        self.google = google
        self.base_url = base_url
        self._clients: dict[int, PeopleClient] = {}

    def wants(self, member_id: int) -> bool:
        return self.store.preferences(member_id, ContactsPreferences).read_contacts

    def books(self, member: Member) -> list[ContactBook]:
        if not self.wants(member.id):
            return []
        return [
            _GoogleBook(self._client(a.id))
            for a in self.store.linked_accounts(member.id)
            if a.provider == SERVICE and a.used_for("contacts")
        ]

    def why_not(self, member: Member) -> str:
        return (UNLINKED_TEXT if self.wants(member.id) else OFF_TEXT).format(name=member.name)

    def _client(self, account_id: int) -> PeopleClient:
        if account_id not in self._clients:
            client = PeopleClient(
                self.base_url,
                lambda: self.google.access_token(account_id),
                lambda: self.google.forget_access_token(account_id),
            )
            client.tally = self.google.tally
            self._clients[account_id] = client
        return self._clients[account_id]


class GoogleContactsModule(Module):
    """IN13: Google's contacts, for the modules that look someone up."""

    name = "google_contacts"
    title = "Google contacts"
    group = SERVICES
    icon = icons.CONTACT_CARD
    summary = "Looks someone up in your own Google contacts."
    outside = Outside("Google")
    cost = "Free"
    kind = "connector"
    requires = ("google", "contact_books")
    provides = "contact_books"
    usual = True
    split_from = "contacts"
    preferences = ContactsPreferences
    website = "Each person turns on Read my contacts in My settings, then links Google again."

    def __init__(self, people_url: str) -> None:
        self.people_url = people_url
        self.google_scopes: tuple[ScopeNeed, ...] = ()

    @classmethod
    def build(cls, setup: ModuleSetup) -> Module | None:
        google = setup.read(GoogleSettings, "google").config()
        return cls(google.people_url) if google else None

    def install(self, ctx: ModuleContext) -> None:
        contacts = GoogleContacts(ctx.services.store, ctx.get(GoogleAccounts), self.people_url)
        ctx.get(Contacts).register(contacts)
        self.google_scopes = (
            ScopeNeed(
                "your contacts",
                (CONTACTS_SCOPE,),
                "Contacts aren't allowed for this account yet. Linking it again lets Themi "
                "look up a number in your contacts when you ask.",
                only_for=contacts.wants,
            ),
        )
