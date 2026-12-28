"""Burnout mode's hello (BO8, the burnout mode audit): a few words after some weeks of it.

- To the person resting, after `FIRST` and then every `THEN`: a hello that needs no answer. It
  never asks how they are, whether they're better or when it ends, and has no question in it.
  It comes without a sound, at a good moment, on a day nothing else came unasked. No answer
  means nothing. [No more of these] is the `burnout_hello` setting on the plan's page.
- To the partner, every `PARTNER_EVERY` while they carry something: how it is on their side, a
  real question, as carrying more wears people down too. [It's a lot] is BO5's ways out, and
  that burnout mode is theirs to use as well. What they say isn't passed on.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.accounts import Member
from themi.channels.events import Button, InboundEvent
from themi.channels.kinds import COMPANY, MessageKind
from themi.channels.outbox import Priority
from themi.localtime import to_utc_iso
from themi.standard.burnout_plan import BurnoutPreferences

if TYPE_CHECKING:
    from themi.standard.burnout import Burnout

KIND = "burnout_hello"
KINDS = (MessageKind(KIND, "neither", held_by=COMPANY, silent=True, private=True),)
FIRST = timedelta(days=21)  # Michael: first guesses, all three
THEN = timedelta(days=30)
PARTNER_EVERY = timedelta(days=30)
BETWEEN = (time(11), time(18))
# What they've kept for these days or set themselves isn't a message out of the blue
THEIRS = {"medicine", "selfcare", "burnout_kept", "reminder"}

HELLO_TEXT = "Just saying hello; no reply needed."
OWNED_TEXT = "What can't wait still has someone on it."
OPEN_TEXT = "If anything would make the days easier, this is a fine place to put it."
ANYTHING_TEXT = "Anything at all, in any words."
NO_MORE_TEXT = (
    'Okay, no more of these. They can come back on "When I\'m running on empty", on the site.'
)
CARRYING_TEXT = (
    "You've been carrying extra for about {long}. How is it on your side? "
    "Some of it can be put down."
)
DOCTOR_TEXT = "If this goes on, a doctor or therapist can be a real help, to them and to you."
FINE_TEXT = "Thank you for saying."
LONG = ("no time", "a month", "two months", "three months", "four months", "five months")


class Hello:
    def __init__(self, burnout: Burnout) -> None:
        self.burnout = burnout
        self.services = burnout.services
        self.db = burnout.db

    async def due(self) -> int:
        """The job: whoever's hello has come, when it suits them."""
        now, sent = clock.now(), 0
        local = now.astimezone(self.burnout.board.tz()).time()
        if not BETWEEN[0] <= local < BETWEEN[1]:
            return 0
        for row in self.db.query("SELECT * FROM burnout WHERE ended_at IS NULL"):
            member = self.services.store.get_member(row["member_id"])
            sent += await self._to_them(row, member, now)
            if (other := self.burnout.partner(member)) is not None:
                sent += await self._to_partner(row, other, now)
        return sent

    def _said(self, row: dict[str, Any], member: Member) -> list[datetime]:
        rows = self.db.query(
            "SELECT sent_at FROM burnout_hellos WHERE burnout_id = ? AND member_id = ? "
            "ORDER BY sent_at",
            (row["id"], member.id),
        )
        return [datetime.fromisoformat(r["sent_at"]) for r in rows]

    def _note(self, row: dict[str, Any], member: Member, now: datetime) -> None:
        self.db.execute(
            "INSERT INTO burnout_hellos (burnout_id, member_id, sent_at) VALUES (?, ?, ?)",
            (row["id"], member.id, to_utc_iso(now)),
        )

    def _good_moment(self, member: Member, kind: str, now: datetime) -> bool:
        """It would go now, and nothing else has come unasked today."""
        outbox = self.services.outbox
        return (
            outbox.send_time(member, Priority.LOW, kind=kind) <= now
            and outbox.sent_today(member.id, but=THEIRS) == 0
        )

    async def _to_them(self, row: dict[str, Any], member: Member, now: datetime) -> int:
        said = self._said(row, member)
        next_at = said[-1] + THEN if said else datetime.fromisoformat(row["started_at"]) + FIRST
        wanted = self.services.store.preferences(member.id, BurnoutPreferences).burnout_hello
        if now < next_at or not wanted or not self._good_moment(member, KIND, now):
            return 0
        now_has = self.burnout.sorter.coverage(member)
        parts = [HELLO_TEXT, OPEN_TEXT]
        if not now_has.unowned and not now_has.nothing:
            parts.insert(1, OWNED_TEXT)
        self._note(row, member, now)
        await self.services.outbox.send(
            member,
            " ".join(parts),
            priority=Priority.NORMAL,
            kind=KIND,
            buttons=[
                Button("Something would help", "burnout", {"do": "would_help"}),
                Button("No more of these", "burnout", {"do": "no_more"}),
            ],
            deadline=now,
        )
        return 1

    async def _to_partner(self, row: dict[str, Any], other: Member, now: datetime) -> int:
        said = self._said(row, other)
        since = said[-1] if said else datetime.fromisoformat(row["started_at"])
        carrying = self.burnout.carrying
        tasks, steps = carrying.carried_by(row, other)
        if (
            now < since + PARTNER_EVERY
            or not (tasks or steps)
            or carrying.said_today(int(row["id"]))  # one a day from burnout mode, at most
            or not self._good_moment(other, "burnout_partner", now)
        ):
            return 0
        months = round((now - datetime.fromisoformat(row["started_at"])) / PARTNER_EVERY)
        long = LONG[months] if months < len(LONG) else f"{months} months"
        parts = [CARRYING_TEXT.format(long=long), *([] if said else [DOCTOR_TEXT])]
        self._note(row, other, now)
        carrying.note_day(int(row["id"]))
        payload = {"do": "much", "tasks": tasks, "steps": steps, "mode": True}
        await self.services.outbox.send(
            other,
            " ".join(parts),
            priority=Priority.NORMAL,
            kind="burnout_partner",
            buttons=[
                Button("It's fine", "burnout", {"do": "fine", "tasks": tasks, "steps": True}),
                Button("It's a lot", "burnout", payload),
            ],
            deadline=now,
        )
        return 1

    async def on_tap(self, event: InboundEvent) -> bool:
        assert event.button is not None
        action, member = event.button.payload.get("do"), event.member
        if action == "would_help":
            text = ANYTHING_TEXT
        elif action == "fine":
            text = FINE_TEXT
        elif action == "no_more":
            self.services.store.save_preferences(
                member, member.id, BurnoutPreferences, burnout_hello=False
            )
            text = NO_MORE_TEXT
        else:
            return False
        if event.button.message_id is not None:
            await self.services.outbox.edit(member, event.button.message_id, text)
        return True
