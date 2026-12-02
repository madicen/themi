"""The bundling offer (EM8b): a kind someone mostly lets wait can come once a day instead.

When a kind's outcomes say it's mostly left (under 30% acted on, 20 or more outcomes),
Themi offers once, in words, to send that kind together once a day. Yes holds that kind's
normal and low messages for them until `BUNDLE_AT` (local), so they arrive together; no is
never asked again for that kind. One offer a day at most. Nothing urgent is ever held.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import TYPE_CHECKING

from themi import clock
from themi.accounts import Member
from themi.channels.events import Button, InboundEvent
from themi.channels.outbox import Outbox, Priority
from themi.energy.receptivity import _kind_words
from themi.localtime import to_local, to_utc_iso

if TYPE_CHECKING:
    from themi.energy.model import EnergyModel

KIND = "bundle_offer"
BUNDLE_AT = time(17)
RELEASE = timedelta(minutes=30)  # held ones go in the half hour from BUNDLE_AT
OFFER_TEXT = (
    "{kinds} often wait a while with you, which is fine. Want them together once a day "
    "instead, around 5 pm?"
)
YES_TEXT = "Done: {kinds} come together around 5 pm."
NO_TEXT = "Okay, they'll keep coming as they are."


class Bundles:
    def __init__(self, model: EnergyModel, outbox: Outbox) -> None:
        self.model = model
        self.outbox = outbox
        self.db = model.db

    async def offer(self) -> int:
        """Offer one kind to each person who has one to offer, once a day at most."""
        now = clock.now()
        offered = 0
        for member in self.model.store.list_members():
            if not member.tracks("message_timing") or not member.reachable:
                continue
            if self.db.scalar(
                "SELECT COUNT(*) FROM energy_bundles WHERE member_id = ? AND offered_at >= ?",
                (member.id, to_utc_iso(now - timedelta(days=1))),
            ):
                continue
            asked = {
                r["kind"]
                for r in self.db.query(
                    "SELECT kind FROM energy_bundles WHERE member_id = ?", (member.id,)
                )
            }
            kinds = [
                k for k in self.model.receptivity.bundle_candidates(member.id) if k not in asked
            ]
            if not kinds:
                continue
            kind = kinds[0]
            self.db.execute(
                "INSERT INTO energy_bundles (member_id, kind, offered_at) VALUES (?, ?, ?)",
                (member.id, kind, to_utc_iso(now)),
            )
            words = _kind_words(kind)
            await self.outbox.send(
                member,
                OFFER_TEXT.format(kinds=words[:1].upper() + words[1:]),
                priority=Priority.LOW,
                kind=KIND,
                buttons=[
                    Button("Yes, once a day", "bundle", {"kind": kind, "answer": "yes"}),
                    Button("No thanks", "bundle", {"kind": kind, "answer": "no"}),
                ],
            )
            offered += 1
        return offered

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        member = self.model.store.get_member(event.member.id)
        kind = str(event.button.payload.get("kind", ""))
        answer = "yes" if event.button.payload.get("answer") == "yes" else "no"
        self.db.execute(
            "UPDATE energy_bundles SET answer = ?, answered_at = ? "
            "WHERE member_id = ? AND kind = ?",
            (answer, to_utc_iso(clock.now()), member.id, kind),
        )
        text = (YES_TEXT if answer == "yes" else NO_TEXT).format(kinds=_kind_words(kind))
        if event.button.message_id is not None:
            await self.outbox.edit(member, event.button.message_id, text, ())

    def held_until(self, member: Member, kind: str, when: datetime) -> datetime | None:
        """For the outbox: when a bundled kind may go (None: it isn't bundled, or now's the
        time)."""
        if not self.db.scalar(
            "SELECT COUNT(*) FROM energy_bundles WHERE member_id = ? AND kind = ? "
            "AND answer = 'yes'",
            (member.id, kind),
        ):
            return None
        local = to_local(when, self.model.timezone)
        start = local.replace(hour=BUNDLE_AT.hour, minute=BUNDLE_AT.minute, second=0, microsecond=0)
        if start <= local < start + RELEASE:
            return None
        return start if local < start else start + timedelta(days=1)
