"""F59g (Michael's idea #257): talk to Themi from the wall, typed or said.

The frame is shared, so the sheet first asks who's talking ("Who's this?", each person's
chip); the choice is kept for TALK_KEEP of use on that frame. A typed line goes in as that
person's own message to Themi (`InboundEvent` with `from_page=True`, as the cook screen's Ask
Themi, CK5), so it does everything a Telegram message does: the same agent, trust tiers and
outbox. A said one goes in as a voice note, which the agent transcribes as it does Telegram's
(through `router.transcribe`) and logs as what was heard. The answers go to Telegram as usual,
and the sheet shows the last few lines of that person's exchange today, from the message log.
Approval cards are answered in Telegram; the sheet says the card went there. A card that asks
which one (F103g: "Laundry soap: which list?") has its buttons here too.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from themi import clock
from themi.channels.events import InboundEvent, VoiceNote
from themi.core import choice_cards
from themi.localtime import member_day, member_day_start

if TYPE_CHECKING:
    from zoneinfo import ZoneInfo

    from themi.accounts import Member
    from themi.accounts.models import LoggedMessage
    from themi.core.services import Services

log = logging.getLogger(__name__)

TALK_KEEP = timedelta(minutes=5)  # who's talking, kept this long after the last use
LINES_SHOWN = 10
MAX_TEXT = 4000
MAX_AUDIO = 2_000_000  # about 30 s of compressed speech, with room to spare
ASIDE_SHOWN = timedelta(minutes=10)
LINE_SHOWN = 400  # a long message (the morning one), shortened in the sheet


@dataclass(frozen=True)
class TalkLine:
    mine: bool  # what they said (or Themi heard), else Themi's
    text: str
    card: bool = False  # an approval card: answered in Telegram
    choices: tuple[tuple[str, str], ...] = ()  # F103g: (token, label) while it waits


class Talking:
    """Who's talking on each frame (or phone), by its CSRF token: kept TALK_KEEP after its
    last use."""

    def __init__(self) -> None:
        self._who: dict[str, tuple[int, datetime]] = {}

    def who(self, viewer: str) -> int | None:
        found = self._who.get(viewer)
        if found is None or clock.now() - found[1] > TALK_KEEP:
            self._who.pop(viewer, None)
            return None
        return found[0]

    def keep(self, viewer: str, member_id: int) -> None:
        self._who[viewer] = (member_id, clock.now())

    def forget(self, viewer: str) -> None:
        self._who.pop(viewer, None)


class Answering:
    """F80c (bug #327): a typed line is answered in the background, so Send comes back at
    once and the box empties; the answer arrives through the sheet's poll. Each person's
    lines go in turn, as two Telegram messages do."""

    def __init__(self) -> None:
        self._runs: set[asyncio.Task[None]] = set()
        self._turns: dict[int, asyncio.Lock] = {}
        self._busy: dict[int, int] = {}

    def start(self, member_id: int, answer: Callable[[], Awaitable[None]]) -> None:
        self._busy[member_id] = self._busy.get(member_id, 0) + 1
        task = asyncio.create_task(self._in_turn(member_id, answer))
        self._runs.add(task)
        task.add_done_callback(self._done)

    def busy(self, member_id: int) -> bool:
        """Still working out an answer for them (the sheet says so under their line)."""
        return self._busy.get(member_id, 0) > 0

    async def settle(self) -> None:
        """Wait for the answers still being worked out (tests; stopping)."""
        while self._runs:
            await asyncio.gather(*self._runs, return_exceptions=True)

    async def _in_turn(self, member_id: int, answer: Callable[[], Awaitable[None]]) -> None:
        turn = self._turns.setdefault(member_id, asyncio.Lock())
        try:
            async with turn:
                await answer()
        finally:
            self._busy[member_id] -= 1

    def _done(self, task: asyncio.Task[None]) -> None:
        self._runs.discard(task)
        if not task.cancelled() and task.exception() is not None:
            log.error("The wall's answer failed", exc_info=task.exception())


def _put_away(m: LoggedMessage) -> bool:
    """BO3: what someone unsafe said, and the reply, leave the shared display in minutes."""
    return m.kind in ("aside", "safety") and clock.now() - m.created_at > ASIDE_SHOWN


def lines(services: Services, member: Member, tz: ZoneInfo) -> tuple[TalkLine, ...]:
    """The last LINES_SHOWN lines of their exchange with Themi today (their day: F34j)."""
    since = member_day_start(member, member_day(member, clock.now(), tz), tz)
    found = [
        m
        for m in services.store.recent_messages(member.id, LINES_SHOWN * 3)
        if m.created_at >= since and m.text.strip() and not _put_away(m)
    ]
    left: dict[int, str] = {}  # SN3: what a module keeps off the wall
    for part in services.wall_parts:
        if part.left_out is not None:
            left.update(part.left_out(member, found))
    found = [m for m in found if left.get(m.id) != ""]
    asked = choice_cards.waiting(services, member)
    out = []
    for m in found[-LINES_SHOWN:]:
        if m.id in left:
            out.append(TalkLine(False, left[m.id]))
            continue
        text = m.text if len(m.text) <= LINE_SHOWN else m.text[: LINE_SHOWN - 1].rstrip() + "…"
        mine = m.direction == "in"
        here = not mine and asked is not None and m.telegram_message_id == asked.message_id
        choices = asked.choices if asked is not None and here else ()
        out.append(TalkLine(mine, text, card=m.kind == "approval", choices=choices))
    return tuple(out)


def typed(services: Services, member: Member, text: str) -> InboundEvent | None:
    """A typed line, as their own message to Themi; None for nothing typed or someone Themi
    can't answer."""
    text = " ".join(text.split())[:MAX_TEXT]
    if not text or not member.reachable:
        return None
    services.store.log_message(member.id, "in", text, "wall", None)
    return InboundEvent(
        "text", member, member.telegram_user_id or 0, None, clock.now(), 0, text=text,
        from_page=True,
    )  # fmt: skip


def said(member: Member, audio: bytes, mime_type: str) -> InboundEvent | None:
    """A clip from the wall's mic, as a voice note: the agent transcribes it."""
    if not audio or len(audio) > MAX_AUDIO or not member.reachable:
        return None
    note = VoiceNote(audio, mime_type.split(";")[0].strip() or "audio/webm", 0)
    return InboundEvent(
        "voice", member, member.telegram_user_id or 0, None, clock.now(), 0, voice=note,
        from_page=True,
    )  # fmt: skip
