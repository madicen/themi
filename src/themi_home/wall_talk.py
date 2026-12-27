"""F59g (Michael's idea #257): talk to Themi from the wall, typed or said. CH3: the wall is a
chat of its own, as Telegram and the website are: what's asked here is answered here, and
nowhere else.

The frame is shared, so the sheet first asks who's talking ("Who's this?", each person's
chip); the choice is kept for TALK_KEEP of use on that frame. What they type, say or tap goes in
as their own message to Themi (`WallChat`, a channel; `InboundEvent.from_page`), so it does
everything a Telegram message does: the same agent, trust tiers and outbox. A clip is a voice
note, which the agent transcribes. The sheet shows the wall's own thread today.

Guests can see the wall. What Themi starts itself is a count on their chip until they open Talk,
and what isn't for a shared screen (an email, a card that isn't everyday: CH4) goes to their
phone or the website, with a line here saying so.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.accounts.models import LoggedMessage
from themi.channels import kinds
from themi.channels.events import Button, VoiceNote
from themi.channels.outbox import Priority
from themi.channels.page_chat import ChatFile, ChatMessage, PageChat
from themi.channels.surfaces import WALL_FIRST, answering_on, answers_on, own_screen_only
from themi.core.agent import ELSEWHERE_TEXT
from themi.localtime import member_day, member_day_start

if TYPE_CHECKING:
    from zoneinfo import ZoneInfo

    from themi.accounts import Member
    from themi.channels.base import Channel
    from themi.core.services import Services

NAME = "wall"
TALK_KEEP = timedelta(minutes=5)  # who's talking, kept this long after the last use
LINES_SHOWN = 10
MAX_TEXT = 4000
MAX_AUDIO = 2_000_000  # about 30 s of compressed speech, with room to spare
ASIDE_SHOWN = timedelta(minutes=10)
LINE_SHOWN = 400  # a long message (the morning one), shortened in the sheet

WAITING_TEXT = "Something's waiting for you on the website."
FILE_TEXT = "That's a file, so it's on your phone or the website."
ON_THE_PHONE_TEXT = "Something's waiting for you on your phone."
WEBSITE = "web_chat"
VIEWS = {"body_double": "/wall/focus"}  # CH6: by the message's kind, for its "Open" button
ANY_KIND = frozenset({"photo", "document"})  # sent as a picture or file, whatever it's about


@dataclass(frozen=True)
class TalkButton:
    index: int
    label: str


@dataclass(frozen=True)
class TalkLine:
    mine: bool  # what they said (or Themi heard), else Themi's
    text: str
    id: int = 0  # the message's number; 0 for a line that can't be answered
    buttons: tuple[TalkButton, ...] = ()
    files: tuple[ChatFile, ...] = ()
    edited: bool = False
    quote: str = ""
    marked: str = ""  # their 👍 or 👎 on it
    view: str = ""  # CH6: the wall's own view of what a link on it opens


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


class WallChat(PageChat):
    """The wall as a channel. F80c (bug #327): each person's lines are answered in turn."""

    reach = 2  # the last place Themi starts a conversation: it's shared
    shared = True  # guests can see it: `Services.awaiting` keeps private cards from it (CH4)
    from_page = True
    typed_kind = "wall"

    def __init__(self, services: Services) -> None:
        super().__init__(services.store, NAME, "wall_messages", "wall_files", WALL_FIRST)
        self.services = services

    async def send_text(
        self,
        member: Member,
        text: str,
        buttons: Sequence[Button] = (),
        *,
        kind: str = "chat",
        link_preview: bool = True,
        chat_id: int | None = None,
        anyone: bool = False,
    ) -> int:
        note = self._kept_off(member, text, kind, buttons)
        if note is None:
            return await super().send_text(member, text, buttons, kind=kind, anyone=anyone)
        other, them = self._elsewhere(member)
        said = await self._say(member, note, other)
        return said if other is None else await other.send_text(them, text, buttons, kind=kind)

    async def send_photo(
        self,
        member: Member,
        photo: bytes,
        caption: str = "",
        *,
        kind: str = "photo",
        buttons: Sequence[Button] = (),
    ) -> int:
        note = self._kept_off(member, caption, kind, buttons)
        if note is None:
            return await super().send_photo(member, photo, caption, kind=kind, buttons=buttons)
        other, them = self._elsewhere(member)
        said = await self._say(member, note, other)
        send: Any = getattr(other, "send_photo", None)
        return said if send is None else await send(them, photo, caption, kind=kind,
                                                    buttons=buttons)  # fmt: skip

    async def send_document(
        self, member: Member, data: bytes, filename: str, caption: str = "", *,
        kind: str = "document",
    ) -> int:  # fmt: skip
        """A frame has nowhere to open a file: it goes to their phone or the website."""
        other, them = self._elsewhere(member)
        said = await self._say(member, FILE_TEXT, other)
        send: Any = getattr(other, "send_document", None)
        return said if send is None else await send(them, data, filename, caption, kind=kind)

    def _kept_off(
        self, member: Member, text: str, kind: str, buttons: Sequence[Button]
    ) -> str | None:
        """What the wall says instead of a message that isn't for a screen guests can see ("":
        nothing more); None for one that is. An answer to what they asked here is, whatever
        it's about, unless a module keeps it off (Santa's side, SN3) or it's a card that isn't
        everyday (CH4)."""
        if own_screen_only.get():
            return ""  # their own line on the sheet already says it's in their chat
        asked = answering_on(member.id) == NAME
        if any(not self.services.may_show_card(b.kind, b.payload) for b in buttons):
            return ELSEWHERE_TEXT if asked else WAITING_TEXT
        if not asked:
            return WAITING_TEXT if kind not in ANY_KIND and kinds.is_private(kind) else None
        now = LoggedMessage(-1, member.id, "out", text, kind, None, clock.now())
        said = [_logged(member, m) for m in self.messages(member, 1)]
        return left_out(self.services, member, [*said, now]).get(now.id)

    def _elsewhere(self, member: Member) -> tuple[Channel | None, Member]:
        """Their phone, or the website (where it waits, if they haven't opened it yet)."""
        channels = self.services.channels
        name = next((n for n in channels.surfaces(member) if n != NAME), None)
        if name is None and WEBSITE in channels:
            website: Any = channels.get(WEBSITE)
            return website, website.join(member)
        return (channels.get(name) if name else None), member

    async def _say(self, member: Member, note: str, other: Channel | None) -> int:
        if not note and other is not None:
            return 0
        if note == WAITING_TEXT and other is not None and getattr(other, "reach", 0) == 0:
            note = ON_THE_PHONE_TEXT
        return await super().send_text(member, note or ELSEWHERE_TEXT, kind="system")


def chat(services: Services) -> WallChat:
    return services.get(WallChat)


def other_surface(services: Services, member: Member) -> tuple[str, str]:
    """CH6: where "Send to my phone" sends, and what the button says; ("", "") with nowhere."""
    channels = services.channels
    name = next((n for n in channels.surfaces(member) if n != NAME), "")
    if not name:
        return "", ""
    phone = getattr(channels.get(name), "reach", 0) == 0
    return name, "Send to my phone" if phone else "Send to the website"


async def pass_on(services: Services, member: Member, message_id: int) -> str:
    """CH6: one of Themi's answers here, to their phone or the website too. What to say."""
    message = chat(services).message(member, message_id)
    name, _ = other_surface(services, member)
    if message is None or not name:
        return "That one isn't here any more."
    picture = next((f for f in message.files if f.is_picture), None)
    kept = chat(services).file(member, picture.id) if picture is not None else None
    with answers_on(member.id, name):
        if kept is not None:
            await services.outbox.send_photo(member, kept[1], message.text, kind=message.kind)
        else:
            await services.outbox.send(
                member, message.text, priority=Priority.REPLY, kind=message.kind
            )
    return "Sent."


def _put_away(kind: str, at: datetime) -> bool:
    """BO3: what someone unsafe said, and the reply, leave the shared display in minutes."""
    return kind in ("aside", "safety") and clock.now() - at > ASIDE_SHOWN


def left_out(services: Services, member: Member, logged: Sequence[LoggedMessage]) -> dict[int, str]:
    """SN3: what a module keeps off the wall, by the message's id in the log."""
    left: dict[int, str] = {}
    for part in services.wall_parts:
        if part.left_out is not None:
            left.update(part.left_out(member, logged))
    return left


def _logged(member: Member, m: ChatMessage) -> LoggedMessage:
    way = "in" if m.direction == "in" else "out"
    return LoggedMessage(m.log_id or 0, member.id, way, m.text, m.kind, m.id, _at(m))


def lines(services: Services, member: Member, tz: ZoneInfo) -> tuple[TalkLine, ...]:
    """The last LINES_SHOWN lines of their exchange with Themi at the wall today (their day:
    F34j)."""
    talk = chat(services)
    since = member_day_start(member, member_day(member, clock.now(), tz), tz)
    found = [
        m
        for m in talk.messages(member, LINES_SHOWN * 3, since)
        if (m.text.strip() or m.files) and not _put_away(m.kind, _at(m))
    ]
    left = left_out(services, member, [_logged(member, m) for m in found])
    found = [m for m in found if left.get(m.log_id or 0) != ""]
    out = []
    for m in found[-LINES_SHOWN:]:
        if m.log_id in left:
            out.append(TalkLine(False, left[m.log_id]))
            continue
        text = m.text if len(m.text) <= LINE_SHOWN else m.text[: LINE_SHOWN - 1].rstrip() + "…"
        out.append(
            TalkLine(
                m.direction == "in",
                text,
                m.id,
                tuple(
                    TalkButton(i, label)
                    for i, label in enumerate(m.buttons)
                    if m.links[i] is None  # a frame has nowhere to open a link
                ),
                m.files,
                m.edited,
                m.quote,
                "".join(m.reactions) if m.direction == "out" else "",
                VIEWS.get(m.kind, "") if any(m.links) else "",
            )
        )
    return tuple(out)


def _at(message: ChatMessage) -> datetime:
    return datetime.fromisoformat(message.created_at)


def voice_note(audio: bytes, mime_type: str) -> VoiceNote | None:
    """A clip from the wall's mic."""
    if not audio or len(audio) > MAX_AUDIO:
        return None
    return VoiceNote(audio, mime_type.split(";")[0].strip() or "audio/webm", 0)
