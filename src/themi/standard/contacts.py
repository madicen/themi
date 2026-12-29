"""Looking someone up in the asking person's own contacts (F66g, Erin's idea #298: "Themi should be
able to read my contacts", right after "At 7pm, remind me to text julie"; IN13: wherever they
keep them).

Each member chooses for themselves, account by account, and only their own contacts are ever
searched: a partner's never are. `look_up_contact` gives the matches' names, phone numbers, emails
and birthdays, as data in a delimited block. A reminder to text or call someone names the number
when exactly one contact matches. Phone numbers and emails aren't logged, and nothing is written
to contacts.
"""

from __future__ import annotations

import re
from typing import Any

from themi.accounts import Member
from themi.accounts.together import and_list
from themi.contacts import Contact, Contacts
from themi.core import keys
from themi.core.prompts import as_data
from themi.core.tools import ToolContext, ToolGroup, tool
from themi.modules import STAYS_HOME, Module, ModuleContext, Said, icons
from themi.modules.groups import BEHIND_THE_SCENES, SERVICES

NAME = "contacts"
NONE_TEXT = "No contact matches {query!r} in {name}'s contacts. Say so; never guess one."
FAILED_TEXT = "{name}'s {books} couldn't be read just now."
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


async def number_for(contacts: Contacts, member: Member, text: str) -> str | None:
    """The one phone number for whoever a reminder says to text or call, or None."""
    found = REACH.search(text)
    if found is None:
        return None
    name = found.group(1).strip()
    return None if name.lower() in NOT_A_NAME else await contacts.number_of(member, name)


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
    "Look someone up in the asking person's own contacts, by name ('Julie', 'Dr. "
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
    if why := contacts.why_not(ctx.member):
        return why
    found = await contacts.search(ctx.member, query)
    people, failed = found.people, set(found.failed)
    if not people and len(query.split()) > 1:  # "Rosa the plumber": all the words name nobody
        for word in query.split():
            if word.lower().strip(".,'") in NOT_A_NAME_WORD:
                continue
            more = await contacts.search(ctx.member, word)
            people += [c for c in more.people if c not in people]
            failed |= set(more.failed)
    name = ctx.member.name
    down = FAILED_TEXT.format(name=name, books=and_list(sorted(failed))) if failed else ""
    if not people:
        return f"{down} Say so." if down else NONE_TEXT.format(query=query, name=name)
    down = f"\n{down} Someone may be missing: say so." if down else ""
    many = (
        f" {len(people)} match: if it isn't clear which they mean, ask, naming them."
        if len(people) > 1
        else ""
    )
    return f"From {name}'s contacts:{many}\n" + as_data("contacts", contact_lines(people)) + down


class ContactBooksModule(Module):
    """IN13: the sources of contacts, asked as one. On whenever one of them is."""

    name = "contact_books"
    title = "Contact sources"
    group = BEHIND_THE_SCENES
    icon = icons.KNOWLEDGE
    summary = "Asks each place a person keeps their contacts, when they ask for someone."
    outside = STAYS_HOME

    def install(self, ctx: ModuleContext) -> None:
        ctx.provide(Contacts())


class ContactsModule(Module):
    """F66g: a member's own contacts, read when they ask."""

    name = NAME
    title = "Contacts"
    group = SERVICES
    icon = icons.KNOWLEDGE
    summary = "Looks up a phone number, email or birthday in your own contacts."
    outside = STAYS_HOME
    sample = (
        Said("what's the number for the plumber?", me=True),
        Said("Your contacts have Rosa's Plumbing at (555) 010-2247."),
    )
    requires = ("contact_books",)
    tool_groups = (CONTACTS_GROUP,)
    website = "Each person lets Themi look in their contacts, account by account, on Accounts."

    def install(self, ctx: ModuleContext) -> None:
        ctx.tool(look_up_contact)
