"""HH3: what Themi says about the ties between people (`themi.accounts.ties`): one asks to be
another's partner, and the one-off word when an update changed who's told."""

from __future__ import annotations

from typing import TYPE_CHECKING

from themi.accounts import Member
from themi.channels.events import Button, InboundEvent
from themi.channels.outbox import Priority

if TYPE_CHECKING:
    from themi.core.services import Services

PAGE = "/people"
BUTTON = "partner_ask"
KIND = "people"
ASK_TEXT = "{name} has put you down as their partner here. Is that right?"
AGREED_TEXT = "You and {name} are partners here."
LEFT_TEXT = "Left as it was."
GONE_TEXT = "That's no longer waiting."
NOTICES = {
    "people_to_tell": (
        "Themi used to pick who hears about a missed medicine, or takes things on, when you're in "
        "burnout mode. It doesn't guess any more: nobody's told until you choose someone."
    ),
    "calendar_details": (
        '"Me and my partner" was showing what\'s on your calendars to every grown-up here, and on '
        "the wall. Only you see it now, until you choose who else does."
    ),
}


class PeopleTalk:
    def __init__(self, services: Services) -> None:
        self.services = services
        self.ties = services.store.ties

    def install(self) -> None:
        self.services.button_handlers[BUTTON] = self.on_button

    async def ask(self, member: Member, person_id: int) -> bool:
        """True once they're partners; until then the other is asked, once a day at most."""
        if self.ties.ask(member, person_id):
            return True
        other = self.services.store.get_member(person_id)
        await self.services.outbox.send(
            other,
            ASK_TEXT.format(name=member.name),
            priority=Priority.LOW,
            kind=KIND,
            buttons=[
                Button("Yes", BUTTON, {"by": member.id, "yes": True}),
                Button("No", BUTTON, {"by": member.id, "yes": False}),
            ],
            dedupe_key=f"partner-ask-{member.id}-{other.id}",
        )
        return False

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        member, by = event.member, int(event.button.payload["by"])
        other = next((m for m in self.ties.asked_by(member) if m.id == by), None)
        if other is None:
            text = GONE_TEXT
        elif event.button.payload["yes"]:
            self.ties.ask(member, by)
            text = AGREED_TEXT.format(name=other.name)
        else:
            self.ties.end(member, by)
            text = LEFT_TEXT
        await self.services.outbox.send(member, text, priority=Priority.REPLY, kind=KIND)

    async def say_changes(self) -> None:
        """The job: what an update changed for someone, once."""
        base = self.services.site_url.rstrip("/")
        for member, notice in self.ties.take_notices():
            text = NOTICES.get(notice)
            if text is None:
                continue
            link = f"\n{base}{PAGE}" if base else ' It\'s on "Your people", on the website.'
            await self.services.outbox.send(
                member,
                text + link,
                priority=Priority.NORMAL,
                kind=KIND,
                dedupe_key=f"notice-{notice}-{member.id}",
                link_preview=False,
            )
