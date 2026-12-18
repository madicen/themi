"""Themi's pronouns, chosen by the family (F35a, Erin's idea #176).

One household choice, since Themi is the same assistant to both: it/its (the default, as
before), she/her, he/him, they/them, or just the name ("Themi" every time, no pronoun).
The list is the prompt's stand-in until Erin gives hers. Themi speaks of itself in the first
person, so the choice shows where Themi is talked about in the third person: a line in both
system prompts (the model's own words, relays included), and the few fixed texts that say
"its own" or "it's back". Set on My settings or in chat (`set_themi_pronouns`).

F87: each person's own pronouns (`themi.accounts.spoken`) are here too: the line in the
system prompt that lists them, and `set_pronouns`, for the speaker or a child of theirs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar, Literal

from themi.accounts import Member
from themi.accounts.household import HouseholdSettings
from themi.accounts.spoken import PRONOUNS
from themi.core.tools import ToolContext, ToolFailed, tool

if TYPE_CHECKING:
    from themi.accounts.store import AccountStore

Choice = Literal["it", "she", "he", "they", "name"]
CHOICES: dict[str, str] = {
    "it": "it/its",
    "she": "she/her",
    "he": "he/him",
    "they": "they/them",
    "name": "just the name",
}
DONE_TEXT = "Done. I'll go by {label}."
NAME_DONE_TEXT = "Done. I'll go by just my name."


class PronounSettings(HouseholdSettings):
    module: ClassVar[str] = "themi"
    themi_pronouns: Choice = "it"


@dataclass(frozen=True)
class Pronouns:
    """The words for Themi in the third person."""

    subject: str  # "she"
    possessive: str  # "her"
    on_own: str  # "on her own"
    back: str  # "she's back"
    will: str  # "she'll"


WORDS: dict[str, Pronouns] = {
    "it": Pronouns("it", "its", "on its own", "it's back", "it'll"),
    "she": Pronouns("she", "her", "on her own", "she's back", "she'll"),
    "he": Pronouns("he", "his", "on his own", "he's back", "he'll"),
    "they": Pronouns("they", "their", "on their own", "they're back", "they'll"),
    "name": Pronouns("Themi", "Themi's", "on Themi's own", "Themi's back", "Themi will"),
}


def pronouns(choice: str) -> Pronouns:
    return WORDS.get(choice, WORDS["it"])


def chosen(store: AccountStore) -> str:
    return store.household(PronounSettings).themi_pronouns


def system_line(choice: str) -> str:
    """The system prompts' line for the choice: none for it/its, as before."""
    if choice == "name":
        return (
            "Themi goes by just the name: when anyone, you included, speaks of Themi in the "
            'third person, say "Themi" each time, never "it", "she", "he" or "they".'
        )
    if choice not in CHOICES or choice == "it":
        return ""
    return (
        f"Themi uses {CHOICES[choice]}: when anyone, you included, speaks of Themi in the "
        f'third person, it\'s "{WORDS[choice].subject}", never "it".'
    )


def with_line(system: str, choice: str) -> str:
    line = system_line(choice)
    return f"{system.rstrip()}\n\n{line}\n" if line else system


def label(choice: str) -> str:
    return CHOICES.get(choice, CHOICES["it"])


def done_text(choice: str) -> str:
    return NAME_DONE_TEXT if choice == "name" else DONE_TEXT.format(label=label(choice))


@tool(
    "set_themi_pronouns",
    "Change the pronouns used for Themi itself, when someone asks ('use she/her for "
    "yourself', 'just go by Themi'). pronouns: it, she, he, they, or name (just the name, no "
    "pronoun). One choice for everyone here.",
    {"pronouns": {"type": "string", "enum": list(CHOICES)}},
)
async def set_themi_pronouns(ctx: ToolContext, args: dict[str, Any]) -> str:
    choice = str(args["pronouns"]).strip().lower()
    if choice not in CHOICES:
        raise ToolFailed("Which: it, she, he, they, or just the name?")
    ctx.services.store.set_household_value(PronounSettings.module, "themi_pronouns", choice)
    said = done_text(choice)
    ctx.replies.append(said)
    ctx.asked.append(said)  # done as they asked, and said: the turn ends here (P2b)
    return said


# ----- each person's own (F87) ------------------------------------------------------------


def people_line(store: AccountStore, member: Member) -> str:
    """The system prompt's line: everyone's pronouns, and those of the speaker's children."""
    people = [*store.list_members(), *store.children_of(member.id)]
    listed = "; ".join(f"{p.called}: {PRONOUNS[p.pronouns]}" for p in people)
    return (
        f"People's pronouns: {listed}. Use these and never guess from a name. The tools' "
        'descriptions say "she" of any child: for a child here, go by this list.'
        if len(people) > len(store.list_members())
        else f"People's pronouns: {listed}. Use these and never guess from a name."
    )


# EV9: "You can go by she" is about Themi, not the speaker
ABOUT_THEMI = re.compile(
    r"\byou (?:can |could |should )?go by\b|\byourself\b"
    r"|\byou(?:'re| are) (?:a )?(?:she|he|they|it)\b",
    re.IGNORECASE,
)


@tool(
    "set_pronouns",
    "Change the pronouns Themi uses for the person asking ('I use they/them', 'call me he'), "
    "or for a child of theirs ('Allie is she/her'). who: '' for themselves, or the child's "
    "name. Another grown-up sets their own. For Themi's own pronouns, set_themi_pronouns.",
    {
        "who": {"type": "string"},
        "pronouns": {"type": "string", "enum": list(PRONOUNS)},
    },
)
async def set_pronouns(ctx: ToolContext, args: dict[str, Any]) -> str:
    store, member = ctx.services.store, ctx.member
    if ABOUT_THEMI.search(ctx.request_text) and not str(args.get("who") or "").strip():
        raise ToolFailed("Not changed: that's about Themi itself, so it's set_themi_pronouns.")
    choice = str(args["pronouns"]).strip().lower()
    if choice not in PRONOUNS:
        raise ToolFailed("Which: she, he or they?")
    who = " ".join(str(args.get("who") or "").split()).casefold()
    if who in ("", "me", member.name.casefold(), member.called.casefold()):
        store.update_settings(member, member.id, pronouns=choice)
        said = f"Done. You're {PRONOUNS[choice]}."
    else:
        child = next(
            (
                c
                for c in store.children_of(member.id)
                if who in (c.name.casefold(), c.called.casefold())
            ),
            None,
        )
        if child is None:
            raise ToolFailed(
                "Only for themselves or a child they're a guardian of. Another grown-up sets "
                "their own, in chat or on My settings."
            )
        store.set_child_pronouns(member, child.id, choice)
        said = f"Done. {child.called} is {PRONOUNS[choice]}."
    ctx.replies.append(said)
    ctx.asked.append(said)  # done as they asked, and said: the turn ends here (P2b)
    return said
