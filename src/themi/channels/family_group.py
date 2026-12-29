"""The family group (34b): one group chat the family is in, with Themi.

IN20a: it can be on any channel that has groups (`group_setup`, `themi.channels.base`), and
the row says which. A chat's number means something only on its own channel.

HH10: who's in it is what the channel says (or whoever has written there), not everyone who
is on it. A shared question doesn't need one: it goes to each person's own chat without it.

An admin adds the bot to a group and sends /familygroup there; that links it (and
"/familygroup off" unlinks it). In the linked group, Themi reads only family members'
messages, and only those meant for it: a command, a mention of the bot, a message starting
with "Themi" (F27), or a Reply to one of its messages. Everything else said there (the
partners talking to each other, anyone outside the family) is left alone, and its words are
never logged.

A message said to Themi in the group is answered in the group: while it's handled,
`group_replies` holds the speaker's member id, and the outbox sends that person's replies
to the group instead of their own chat. A question for the family (an alignment prompt) is
sent to the group on purpose (`Outbox.send(..., to_group=True)`), and waits until everyone
is free and predicted receptive.

Everyone in the group reads what goes there, so it's shielded with the stricter partner's
settings (`shared_reader`): shielding on if anyone has it on, the highest strength, gentle
phrasing if anyone likes it gentle. Model calls for it run on the backend of the person
it's for (the owner), as shared tasks do.
"""

from __future__ import annotations

from collections.abc import Collection
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import datetime

from themi import clock
from themi.accounts import Member
from themi.localtime import to_utc_iso
from themi.storage.db import Database

TELEGRAM = "telegram"

# The member whose replies go to the family group, while their group message is handled.
group_replies: ContextVar[int | None] = ContextVar("group_replies", default=None)


@dataclass(frozen=True)
class LinkedGroup:
    chat_id: int
    title: str
    linked_by: int | None
    linked_at: datetime
    channel: str = TELEGRAM


class FamilyGroup:
    def __init__(self, db: Database) -> None:
        self.db = db

    def get(self) -> LinkedGroup | None:
        row = self.db.one("SELECT * FROM family_group WHERE id = 1")
        if row is None:
            return None
        return LinkedGroup(
            row["chat_id"],
            row["title"],
            row["linked_by"],
            datetime.fromisoformat(row["linked_at"]),
            row["channel"],
        )

    def chat_id(self, channel: str | None = None) -> int | None:
        """The linked group's chat; with `channel`, only if it's on that one."""
        group = self.get()
        return None if group is None or channel not in (None, group.channel) else group.chat_id

    def is_family(self, chat_id: int, channel: str = TELEGRAM) -> bool:
        group = self.get()
        return group is not None and (group.chat_id, group.channel) == (chat_id, channel)

    def people(self) -> frozenset[int]:
        """The members known to be in it."""
        if self.chat_id() is None:
            return frozenset()
        rows = self.db.query("SELECT member_id FROM family_group_people")
        return frozenset(int(r["member_id"]) for r in rows)

    def joined(self, member_id: int) -> None:
        self.db.execute(
            "INSERT OR IGNORE INTO family_group_people (member_id) VALUES (?)", (member_id,)
        )

    def left(self, member_id: int) -> None:
        self.db.execute("DELETE FROM family_group_people WHERE member_id = ?", (member_id,))

    def link(
        self,
        chat_id: int,
        title: str,
        by: Member,
        people: Collection[int] = (),
        *,
        channel: str = TELEGRAM,
    ) -> None:
        """`people`: the members in it, with whoever linked it. There's one group: this takes
        the place of any other, on whichever channel."""
        self.db.execute(
            "INSERT INTO family_group (id, chat_id, title, linked_by, linked_at, channel) "
            "VALUES (1, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET chat_id = excluded.chat_id, "
            "title = excluded.title, linked_by = excluded.linked_by, "
            "linked_at = excluded.linked_at, channel = excluded.channel",
            (chat_id, title[:200], by.id, to_utc_iso(clock.now()), channel),
        )
        self.db.execute("DELETE FROM family_group_people")
        for member_id in {by.id, *people}:
            self.joined(member_id)

    def unlink(self) -> bool:
        self.db.execute("DELETE FROM family_group_people")
        return bool(self.db.update("DELETE FROM family_group WHERE id = 1"))

    def moved(self, old_chat_id: int, new_chat_id: int) -> bool:
        """Telegram made the group a supergroup: same group, a new chat id."""
        return bool(
            self.db.update(
                "UPDATE family_group SET chat_id = ? WHERE chat_id = ? AND channel = ?",
                (new_chat_id, old_chat_id, TELEGRAM),
            )
        )


def replies_to_group(member: Member) -> bool:
    """Is this member's reply, right now, going to the family group?"""
    return group_replies.get() == member.id


def shared_reader(owner: Member, members: list[Member]) -> Member:
    """Who a group message is shielded for: the owner (whose AI backend rewrites it), with
    the strictest PDA settings of everyone in the group (`members`)."""
    readers = members or [owner]
    shielded = [m for m in readers if m.pda_enabled]
    notes = "; ".join(dict.fromkeys(m.phrasing_notes for m in readers if m.phrasing_notes))
    return replace(
        owner,
        pda_enabled=bool(shielded),
        pda_strength=max((m.pda_strength for m in shielded), default=owner.pda_strength),
        phrasing="gentle" if any(m.phrasing == "gentle" for m in readers) else owner.phrasing,
        phrasing_notes=notes,
    )
