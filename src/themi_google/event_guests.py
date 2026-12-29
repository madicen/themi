"""IN6a: changing or deleting an event with guests, at a service that emails them by itself.

Google changes an event quietly. Elsewhere the guests, people outside the household, get an
email, so it always waits for a yes on a card that says so, whatever the trust tier. The hub
refuses such a change otherwise (`GuestsWouldHear`): an event can gain guests between the card
and the yes.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import TYPE_CHECKING, Any

from themi.autonomy import ExecutionContext
from themi.calendars import CalendarError, CalendarHub, ChangedMeanwhile, GuestsWouldHear
from themi.core.tools import ToolFailed

if TYPE_CHECKING:
    from themi_google.events import Found

log = logging.getLogger(__name__)

GUESTS_TEXT = "{guests} will get an email about this."
DECLINED_TEXT = "It's someone else's invitation, so they may hear that you declined."
HAS_GUESTS_TEXT = (
    "That event has guests who'd get an email about it, so nothing changed. Ask for it again and "
    "the card will say who hears."
)
CHANGED_TEXT = (
    "Someone else was changing that event at the same time, so Themi left it alone. Ask again "
    "if it still needs changing."
)

Executor = Callable[[dict[str, Any], ExecutionContext], Awaitable[str]]


async def who_hears(hub: CalendarHub, copies: Sequence[Found], *, deleting: bool) -> list[str]:
    """What the card says about guests; nothing when nobody outside would hear. Someone else's
    invitation can only be deleted."""
    lines: list[str] = []
    for each in copies:
        account = hub.store.get_linked_account(each.account_id)
        if hub.service_of(account).can.quiet:
            continue
        try:
            event = await hub.get(each.account_id, each.calendar_id, each.event_id)
        except CalendarError as exc:  # the hub asks again when it's done
            log.info("Couldn't check an event's guests (%s)", type(exc).__name__)
            continue
        if not event.organizes:
            if not deleting:
                raise ToolFailed(
                    f"{each.title} is an invitation from someone else, so only they can change "
                    "it. Nothing was changed."
                )
            lines.append(DECLINED_TEXT)
        elif event.guests:
            guests = "1 guest" if event.guests == 1 else f"{event.guests} guests"
            lines.append(GUESTS_TEXT.format(guests=guests))
    return list(dict.fromkeys(lines))


def said_plainly(executor: Executor) -> Executor:
    """An approved change that can't go ahead for either reason is told, not tried again."""

    async def run(payload: dict[str, Any], ctx: ExecutionContext) -> str:
        try:
            return await executor(payload, ctx)
        except GuestsWouldHear:
            return HAS_GUESTS_TEXT
        except ChangedMeanwhile:
            return CHANGED_TEXT

    return run
