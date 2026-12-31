"""What a grown-up and Themi say to each other that the wall's talk sheet mustn't show: a child
reads it too. Santa's side (SN3) and the ball drop's (NY4) both keep theirs this way.

A module has one of these with a table of its own (`member_id`, `way`, `message_id`: ids, never
words) and the message kinds that are always private. Its private tools call `keep` first; its
wall part gives `left_out` to the talk sheet.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any

from themi.accounts import Member
from themi.ai.router import current_reply
from themi.channels.surfaces import on_a_shared_screen

if TYPE_CHECKING:
    from themi.accounts.models import LoggedMessage
    from themi.core.services import Services

IN_CHAT = "I've answered in your chat."


class OffTheWall:
    def __init__(self, services: Services, table: str, kinds: tuple[str, ...]) -> None:
        self.services = services
        self.table = table
        self.kinds = kinds
        self._turns: set[int] = set()  # replies being written that used a private tool

    def install(self) -> None:
        self.services.outbox.sent_listeners.append(self._sent)

    def keep(self, member: Member, text: str) -> None:
        """This turn's lines, theirs and Themi's, are left out of the wall's talk sheet."""
        heard = [
            m for m in self.services.store.recent_messages(member.id, 30) if m.direction == "in"
        ]
        same = [m for m in heard if m.text == text] or heard
        if same:
            self._private(member.id, "in", same[-1].id)
        reply = current_reply.get()
        if reply is not None:
            self._turns.add(reply)
            self.services.outbox.own_screen_replies.add(reply)  # CH3: said at the wall or not

    def _private(self, member_id: int, way: str, message_id: int) -> None:
        self.services.store.db.execute(
            f"INSERT OR IGNORE INTO {self.table} (member_id, way, message_id) VALUES (?, ?, ?)",
            (member_id, way, message_id),
        )

    def _sent(self, row: dict[str, Any], message_id: int | None) -> None:
        ours = row["kind"] in self.kinds  # by its id: an edit is logged as one
        if (ours or row["reply_id"] in self._turns) and message_id is not None:
            self._private(row["member_id"], "out", message_id)

    def left_out(
        self,
        member: Member,
        said: Sequence[LoggedMessage],
        also: Callable[[LoggedMessage, bool], str | None] = lambda m, at_the_wall: None,
    ) -> dict[int, str]:
        """For the wall's talk sheet: the lines it leaves out, and what it says instead of one
        said at the wall itself. `also`: what else is left out, given the line and whether what
        they last said was said at the wall."""
        rows = self.services.store.db.query(
            f"SELECT way, message_id FROM {self.table} WHERE member_id = ?", (member.id,)
        )
        private = {(r["way"], r["message_id"]) for r in rows}
        out: dict[int, str] = {}
        at_the_wall = False
        for m in said:
            if m.direction == "out":
                ours = m.kind in self.kinds or ("out", m.telegram_message_id) in private
                instead = "" if ours else also(m, at_the_wall)
            else:
                at_the_wall = on_a_shared_screen(m.telegram_message_id)
                here = IN_CHAT if at_the_wall else ""
                instead = here if ("in", m.id) in private else also(m, at_the_wall)
            if instead is not None:
                out[m.id] = instead
        return out
