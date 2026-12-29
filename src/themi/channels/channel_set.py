"""CR20b: the channels a Themi has, as one channel for the core (the outbox, the agent).

Each channel module adds its channel (`ctx.channel`). What a channel receives goes to the
agent as before, with the surface it came from. CH2: what Themi says back goes there, for as
long as it's being answered (`surfaces.answering`); what Themi starts itself goes to the
person's own surface: the one they chose ("Where Themi writes to you first"), else one that
reaches a phone (Telegram, Slack, Discord), else a page (the website, then the wall).

CH1: an edit or a reaction goes to the surface the message is on, which its number says.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import datetime
from typing import TYPE_CHECKING, Any

from themi.channels.surfaces import BAND, SLACK_FIRST, answering_on, answers_on

if TYPE_CHECKING:
    from themi.accounts import Member
    from themi.channels.base import Channel
    from themi.channels.events import Button, InboundEvent, InboundHandler
    from themi.channels.family_group import FamilyGroup


SPOKEN = {
    "telegram": "Telegram",
    "slack": "Slack",
    "discord": "Discord",
    "web_chat": "its website's chat",
    "wall": "a screen at home",
}


class _Noted:
    """A channel's own handler: what's said in answer goes back where they said it (CH2)."""

    def __init__(self, channels: ChannelSet, name: str) -> None:
        self.channels = channels
        self.name = name

    async def handle(self, event: InboundEvent, channel: Channel) -> None:
        if self.channels.handler is not None:
            with answers_on(event.member.id, self.name):
                await self.channels.handler.handle(replace(event, surface=self.name), channel)


class ChannelSet:
    def __init__(self) -> None:
        self.channels: dict[str, Channel] = {}  # in the order they were added
        self._handler: InboundHandler | None = None
        self.family_group: FamilyGroup | None = None  # IN20a: which channel it's on

    # ----- the set --------------------------------------------------------------------

    def add(self, name: str, channel: Channel) -> None:
        self.channels[name] = channel
        channel.handler = _Noted(self, name)

    def get(self, name: str) -> Channel | None:
        return self.channels.get(name)

    def __contains__(self, name: object) -> bool:
        return name in self.channels

    @property
    def handler(self) -> InboundHandler | None:
        return self._handler

    @handler.setter
    def handler(self, handler: InboundHandler | None) -> None:
        self._handler = handler

    def in_words(self) -> str:
        """HH1: how people talk with Themi here, for its persona: "over Telegram", "over Slack
        and its website's chat"."""
        names = [SPOKEN.get(name, name.replace("_", " ")) for name in self.channels]
        if not names:
            return "in chat"
        *others, last = names
        return f"over {', '.join(others)} and {last}" if others else f"over {last}"

    def surfaces(self, member: Member) -> list[str]:
        """The surfaces they can be written to on, the first to try first."""
        on = [n for n in self.channels if n in member.channels and self._can_reach(n, member)]
        on.sort(key=lambda name: getattr(self.channels[name], "reach", 0))
        if member.first_surface in on:
            on.remove(member.first_surface)
            on.insert(0, member.first_surface)
        return on

    def _can_reach(self, name: str, member: Member) -> bool:
        """IN20b1: False while the service refuses what Themi writes to them (they left the
        Discord server): it goes to their next surface."""
        can_reach: Any = getattr(self.channels[name], "can_reach", None)
        return can_reach is None or bool(can_reach(member))

    def surface_for(self, member: Member) -> str | None:
        """Where to write to them now: where they're being answered, else their own surface.
        None: nowhere."""
        here = answering_on(member.id)
        if here in self.channels and self._can_reach(here, member):
            return here
        return next(iter(self.surfaces(member)), None)

    def channel_for(self, member: Member) -> Channel:
        if not self.channels:
            raise LookupError("this Themi has no channel to write on")
        name = self.surface_for(member)
        # On none, the first channel: a send to someone not paired fails there, and says so.
        return self.channels[name] if name else next(iter(self.channels.values()))

    def channel_of(self, member: Member, message_id: int) -> Channel:
        """CH1: the channel the message is on, by its number."""
        for channel in self.channels.values():
            first = getattr(channel, "first_number", None)
            if first is not None and first < message_id < first + BAND:
                return channel
        if message_id > SLACK_FIRST:
            raise LookupError("that message is on a surface this Themi doesn't have now")
        # Telegram numbers its own; Slack's were small before CH1. No other surface's are.
        phones = [
            c
            for c in self.channels.values()
            if getattr(c, "first_number", None) is None or getattr(c, "had_small_numbers", False)
        ]
        theirs = [self.channels[n] for n in self.surfaces(member) if self.channels[n] in phones]
        return next(iter(theirs or phones), None) or self.channel_for(member)

    def surface_of(self, member: Member, message_id: int) -> str | None:
        """The name of the surface the message is on."""
        try:
            on = self.channel_of(member, message_id)
        except LookupError:
            return None
        return next((name for name, c in self.channels.items() if c is on), None)

    def is_shared(self, name: str | None) -> bool:
        """CH3: a screen others in the house can see."""
        return name is not None and bool(getattr(self.channels.get(name), "shared", False))

    # ----- as one channel -------------------------------------------------------------

    @property
    def last_poll_at(self) -> datetime | None:
        polls = [c.last_poll_at for c in self.channels.values() if c.last_poll_at is not None]
        return max(polls) if polls else None

    async def start(self) -> None:
        for channel in self.channels.values():
            await channel.start()

    async def stop(self) -> None:
        for channel in self.channels.values():
            await channel.stop()

    async def run(self, stop: asyncio.Event | None = None) -> None:
        await asyncio.gather(*(c.run(stop) for c in self.channels.values()))

    async def poll_once(self) -> int:
        """Each channel that polls, once (the tests', and the simulator's)."""
        total = 0
        for channel in self.channels.values():
            poll = getattr(channel, "poll_once", None)
            if poll is not None:
                total += await poll()
        return total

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
        channel = self._group(chat_id) if chat_id is not None else self.channel_for(member)
        return await channel.send_text(
            member,
            text,
            buttons,
            kind=kind,
            link_preview=link_preview,
            chat_id=chat_id,
            anyone=anyone,
        )

    async def edit_text(
        self,
        member: Member,
        message_id: int,
        text: str,
        buttons: Sequence[Button] = (),
        *,
        chat_id: int | None = None,
        anyone: bool = False,
    ) -> None:
        if chat_id is not None:
            channel = self._group(chat_id)
        else:
            channel = self.channel_of(member, message_id)
        await channel.edit_text(member, message_id, text, buttons, chat_id=chat_id, anyone=anyone)

    @asynccontextmanager
    async def typing(self, member: Member) -> AsyncIterator[None]:
        async with self.channel_for(member).typing(member):
            yield

    async def publish_commands(self, commands: Sequence[tuple[str, str]]) -> None:
        for channel in self.channels.values():
            await channel.publish_commands(commands)

    async def send_photo(
        self,
        member: Member,
        photo: bytes,
        caption: str = "",
        *,
        kind: str = "photo",
        buttons: Sequence[Button] = (),
    ) -> int:
        send: Any = getattr(self.channel_for(member), "send_photo", None)
        if send is None:
            raise NotImplementedError("this channel can't send pictures")
        if buttons:
            return await send(member, photo, caption, kind=kind, buttons=buttons)
        return await send(member, photo, caption, kind=kind)

    def caption_limit(self, member: Member) -> int | None:
        """DC4: the longest caption the member's channel puts under a picture with its
        buttons; None when the words and buttons go as their own message after it; 0 when
        it shows no pictures."""
        channel = self.channel_for(member)
        if getattr(channel, "send_photo", None) is None:
            return 0
        limit: Any = getattr(channel, "caption_limit", None)
        return None if limit is None else limit(member)

    async def edit_caption(
        self,
        member: Member,
        message_id: int,
        caption: str,
        buttons: Sequence[Button] = (),
        *,
        anyone: bool = False,
    ) -> None:
        edit: Any = getattr(self.channel_of(member, message_id), "edit_caption", None)
        if edit is None:
            raise NotImplementedError("this channel can't edit a picture's words")
        await edit(member, message_id, caption, buttons, anyone=anyone)

    async def send_document(
        self, member: Member, data: bytes, filename: str, caption: str = "", *,
        kind: str = "document",
    ) -> int:  # fmt: skip
        send: Any = getattr(self.channel_for(member), "send_document", None)
        if send is None:
            raise NotImplementedError("this channel can't send files")
        return await send(member, data, filename, caption, kind=kind)

    async def react(self, member: Member, message_id: int, emoji: str) -> None:
        react: Any = getattr(self.channel_of(member, message_id), "react", None)
        if react is not None:
            await react(member, message_id, emoji)

    def group_setups(self) -> list[str]:
        """IN20a: how to set the household's group up, on each channel that has groups."""
        found = [getattr(c, "group_setup", None) for c in self.channels.values()]
        return [words for words in found if words]

    def _group(self, chat_id: int) -> Channel:
        """IN20a: the channel the household's group is on. A chat that isn't the linked group
        (it was unlinked or replaced since) gets nothing: the number alone doesn't say which
        channel it was on."""
        group = self.family_group.get() if self.family_group is not None else None
        if group is None or group.chat_id != chat_id:
            raise LookupError("that chat isn't the linked group")
        if group.channel not in self.channels:
            raise LookupError(f"the group's channel ({group.channel}) is off")
        return self.channels[group.channel]
