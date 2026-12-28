"""A member's own Google contacts, read-only (F66g, Erin's idea #298: "Themi should be
able to read my contacts", right after "At 7pm, remind me to text julie").

Each member chooses for themselves ("Read my contacts", off by default). Only then is
Google asked for `contacts.readonly` when they link (or link again), and only their own
contacts are ever searched: a partner's never are. `look_up_contact` gives the matches'
names, phone numbers, emails and birthdays, as data in a delimited block. A reminder to
text or call someone names the number when exactly one contact matches. Phone numbers and
emails aren't logged, and nothing is written to contacts.
"""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING, Any, ClassVar

from pydantic import Field

from themi.accounts import Member
from themi.accounts.preferences import Preferences
from themi.core.prompts import as_data
from themi.core.tools import ToolContext, ToolGroup, tool
from themi.modules import Module, ModuleContext, ModuleSetup, Outside, Said, icons
from themi.modules.groups import SERVICES
from themi_google import keys
from themi_google.connectors.google import GoogleAccounts, ScopeNeed
from themi_google.connectors.google.oauth import CONTACTS_SCOPE
from themi_google.connectors.gpeople import Contact, PeopleClient, PeopleError
from themi_google.google_settings import GoogleSettings

if TYPE_CHECKING:
    from themi.core.services import Services

log = logging.getLogger(__name__)

NAME = "contacts"
OFF_TEXT = (
    "{name} hasn't turned on Read my contacts. It's their own choice: My settings, under "
    "Contacts, then link their Google account again on Accounts. Say so plainly; never "
    "guess a number."
)
UNLINKED_TEXT = (
    "{name}'s Google account doesn't allow contacts yet: they link it again on Accounts "
    "(the page says Link again for your contacts). Say so; never guess a number."
)
NONE_TEXT = "No contact matches {query!r} in {name}'s contacts. Say so; never guess one."
# "text julie", "call Dr. Patel", "message mom back": who a reminder is to get in touch with
REACH = re.compile(
    r"\b(?:text|call|phone|ring|message|email|e-mail)\s+(?:back\s+)?"
    r"((?:dr\.?\s+)?[A-Za-z][\w'-]*(?:\s+[A-Z][\w'-]*)?)",
    re.IGNORECASE,
)
NOT_A_NAME = frozenset(
    "me him her them us back about the a an my our your his their someone somebody "
    "everyone people".split()
)

CONTACTS_GROUP = ToolGroup(
    name="contacts",
    description="a person's phone number, email address or birthday from their own contacts",
    words=(
        r"contacts?\b|phone number|number for|\w+'s number|(?:her|his|their) number|email address|"
        r"birthday|\b(?:text|call|ring) (?!me\b)\w+"
    ),
    examples=(
        "What's Julie's number?",
        "Can you read my contacts?",
        "Look up Dr. Patel's phone number",
        "What's my sister's email address?",
        "When is Sam's birthday?",
        "Do I have a number for the plumber?",
        "Find the vet's office in my contacts",
        "What's Aunt May's cell?",
        "Is Jordan in my contacts?",
        "Give me Priya's email",
        "What number do I have for the dentist?",
        "When's my mom's birthday again?",
    ),
    tools=("look_up_contact",),
    order=72,
)


class ContactsPreferences(Preferences):
    """F66g: whether Themi may read this member's own Google contacts."""

    module: ClassVar[str] = NAME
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


class Contacts:
    def __init__(self, services: Services, google: GoogleAccounts, base_url: str) -> None:
        self.services = services
        self.google = google
        self.base_url = base_url
        self._clients: dict[int, PeopleClient] = {}

    def wants(self, member_id: int) -> bool:
        return self.services.store.preferences(member_id, ContactsPreferences).read_contacts

    def account_for(self, member: Member) -> int | None:
        """Their first linked account that allows contacts."""
        for account in self.services.store.linked_accounts(member.id):
            if account.enabled and account.allows(CONTACTS_SCOPE):
                return account.id
        return None

    def client(self, account_id: int) -> PeopleClient:
        if account_id not in self._clients:
            client = PeopleClient(
                self.base_url,
                lambda: self.google.access_token(account_id),
                lambda: self.google.forget_access_token(account_id),
            )
            client.tally = self.google.tally
            self._clients[account_id] = client
        return self._clients[account_id]

    async def search(self, member: Member, query: str) -> list[Contact] | str:
        """Their matches, or the words to say why there are none to give."""
        if not self.wants(member.id):
            return OFF_TEXT.format(name=member.name)
        account = self.account_for(member)
        if account is None:
            return UNLINKED_TEXT.format(name=member.name)
        try:
            return await self.client(account).search(query)
        except PeopleError as exc:
            log.info("Contacts for member %s: %s", member.id, exc)
            return f"Google contacts couldn't be read just now ({exc}). Say so."

    async def number_for(self, member: Member, text: str) -> str | None:
        """The one phone number for whoever a reminder says to text or call, or None."""
        found = REACH.search(text)
        if found is None or not self.wants(member.id) or self.account_for(member) is None:
            return None
        name = found.group(1).strip()
        if name.lower() in NOT_A_NAME:
            return None
        matches = await self.search(member, name)
        if isinstance(matches, str):
            return None
        phones = [c for c in matches if c.phones]
        return phones[0].phones[0] if len(phones) == 1 else None


def contact_lines(contacts: list[Contact]) -> str:
    lines = []
    for c in contacts:
        parts = [c.name or "(no name)"]
        if c.phones:
            parts.append("phone " + ", ".join(c.phones))
        if c.emails:
            parts.append("email " + ", ".join(c.emails))
        if c.birthday:
            parts.append(f"birthday {c.birthday}")
        lines.append("- " + "; ".join(parts))
    return "\n".join(lines)


# Words in "Rosa the plumber" or "my dentist Dr Lee" that name nobody on their own.
NOT_A_NAME_WORD = frozenset(
    "the a an my our his her their from at of and for dr dr. mr mrs ms".split()
)


@tool(
    "look_up_contact",
    "Look someone up in the asking person's own Google contacts, by name ('Julie', 'Dr. "
    "Patel'): their phone numbers, emails and birthday. Only theirs, never a partner's. "
    "When they want to text or call someone, give the number from here; never make one up.",
    {"name": {"type": "string", "description": "The name as they said it."}},
)
async def look_up_contact(ctx: ToolContext, args: dict[str, Any]) -> str:
    contacts = ctx.services.maybe(keys.contacts)
    assert contacts is not None
    query = " ".join(str(args.get("name") or "").split())
    if not query:
        return "Say whose details to look up."
    found = await contacts.search(ctx.member, query)
    if isinstance(found, str):
        return found
    if not found and len(query.split()) > 1:  # "Rosa the plumber": Google wants every word
        for word in query.split():
            if word.lower().strip(".,'") in NOT_A_NAME_WORD:
                continue
            more = await contacts.search(ctx.member, word)
            if isinstance(more, list):
                found += [c for c in more if c not in found]
    if not found:
        return NONE_TEXT.format(query=query, name=ctx.member.name)
    many = (
        f" {len(found)} match: if it isn't clear which they mean, ask, naming them."
        if len(found) > 1
        else ""
    )
    return f"From {ctx.member.name}'s contacts:{many}\n" + as_data("contacts", contact_lines(found))


class ContactsModule(Module):
    """F66g: a member's own Google contacts, read when they ask."""

    name = NAME
    title = "Contacts"
    group = SERVICES
    icon = icons.KNOWLEDGE
    summary = "Looks up a phone number, email or birthday in your own Google contacts."
    outside = Outside("Google")
    sample = (
        Said("what's the number for the plumber?", me=True),
        Said("Your contacts have Rosa's Plumbing at (555) 010-2247."),
    )
    cost = "Free"
    kind = "connector"
    requires = ("google",)
    preferences = ContactsPreferences
    tool_groups = (CONTACTS_GROUP,)
    website = "Each person turns on Read my contacts in My settings, then links Google again."

    def __init__(self, people_url: str) -> None:
        self.people_url = people_url
        self.google_scopes: tuple[ScopeNeed, ...] = ()

    @classmethod
    def build(cls, setup: ModuleSetup) -> Module | None:
        google = setup.read(GoogleSettings, "google").config()
        return cls(google.people_url) if google else None

    def install(self, ctx: ModuleContext) -> None:
        contacts = ctx.provide(Contacts(ctx.services, ctx.get(GoogleAccounts), self.people_url))
        self.google_scopes = (
            ScopeNeed(
                "your contacts",
                (CONTACTS_SCOPE,),
                "Contacts aren't allowed for this account yet. Linking it again lets Themi "
                "look up a number in your contacts when you ask.",
                only_for=contacts.wants,
            ),
        )
        ctx.tool(look_up_contact)
