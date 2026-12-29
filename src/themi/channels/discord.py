"""IN20b: Discord, as a channel: each person's direct messages with Themi's bot, and one channel
of the household's server as its group.

Receiving: `discord_gateway` holds the connection. A tap or a command is acknowledged the moment
it arrives (Discord wants that within 3 seconds; a reply can take longer), and everything goes
to a worker that handles one thing at a time, in order. After a fresh sign-in, each known chat
is read from the last message handled, for what was missed.

Who may talk to Themi: a member whose `discord` identity is this account, or someone sending an
invite code (Discord gives a bot no email addresses to know people by). Everyone else gets one
line on how to pair, which counts towards five wrong tries an hour; their words aren't logged.

Discord refuses direct messages to someone who shares no server with the bot, or has turned
them off. Such a person can't be reached (`can_reach`) until they write again or a day has
passed: their messages go to their next surface, and an admin hears of it once.

The group: `/familygroup` in a channel of the server. Themi has no permission to read what
people write there, except a message that mentions it (a reply to it does), so nothing else
said there ever arrives with its words.

Numbers: Discord's ids are whole numbers past Themi's bands, so `discord_messages` gives each
message one of Themi's, from 6 billion.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta
from typing import Any, ClassVar
from urllib.parse import quote

from themi import clock
from themi.accounts import AccountStore, InviteError, Member
from themi.accounts.at_home import at_home
from themi.accounts.together import together
from themi.channels import discord_words
from themi.channels.buttons import (
    ALREADY_HANDLED_TEXT,
    NOT_YOURS_TEXT,
    Tap,
    claim,
    note_message,
    store_tokens,
)
from themi.channels.discord_api import DISCORD_API, DiscordApi, DiscordError, Sleep
from themi.channels.discord_gateway import Gateway, Refused
from themi.channels.discord_group import can_see
from themi.channels.events import (
    MAX_PICTURE_BYTES,
    Button,
    ButtonPress,
    InboundEvent,
    InboundHandler,
    MaybeSent,
    Picture,
    Reaction,
    Unreachable,
    VoiceNote,
    picture_like,
)
from themi.channels.family_group import FamilyGroup, replies_to_group
from themi.channels.surfaces import DISCORD_FIRST
from themi.localtime import to_utc_iso
from themi.logs import quiet_chatty_libraries
from themi.storage.meta import remember, remembered
from themi.storage.secrets import Secret

log = logging.getLogger(__name__)

NAME = "discord"
MAX_VOICE_BYTES = 20 * 1024 * 1024
MAX_FILE_BYTES = 20 * 1024 * 1024  # what Discord takes from a bot by default
PICTURE_LOG = "[a picture]"
TYPING_REFRESH_SECONDS = 8  # Discord shows it for ten
PAIRING_FAILURE_LIMIT = 5
PAIRING_WINDOW = timedelta(hours=1)
CODE = re.compile(r"^[A-Za-z0-9]{4}[- ]?[A-Za-z0-9]{4}$")  # an invite code, typed loosely
MISSED_FOR = timedelta(days=1)  # older than this, what was missed is left alone
TRY_AGAIN_AFTER = timedelta(days=1)  # someone Discord wouldn't let Themi write to
UNREACHABLE_KEY = "discord.unreachable"  # {member id: when Discord first said so}
COMMAND_NAME = re.compile(r"^[-_a-z0-9]{1,32}$")
GROUP_COMMAND = "familygroup"
GROUP_BUTTON = "themi-group:"  # its own buttons, which any admin may press

# Discord's codes and kinds
NO_SHARED_SERVER, NO_DIRECT_MESSAGES = 50278, 50007
WRITTEN = (0, 19)  # an ordinary message, and a reply; the rest are Discord's own notices
A_COMMAND, A_TAP = 2, 3
ONLY_THEY_SEE = 1 << 6

PAIRED_TEXT = "Hi {name}! You're connected to Themi here in Discord."
BAD_CODE_TEXT = "That code didn't work. An admin can make a fresh one on the website."
NOT_PAIRED_TEXT = (
    "Hi! I'm Themi, an assistant for the people who've set me up. If that's you, send me "
    "the code an admin has for you, on Themi's website."
)
NOT_HERE_TEXT = "I only answer in the family group and in direct messages. Write to me there."
GROUP_LINKED_TEXT = (
    "This is the family group now. Here I only see messages that mention me, replies to me and "
    "commands. I'll ask questions for {you_all} here, at times that suit {you_all}."
)
GROUP_UNLINKED_TEXT = "This isn't the family group any more. I'll stay quiet here."
GROUP_NOT_LINKED_TEXT = "This channel wasn't the family group."
GROUP_ADMIN_ONLY_TEXT = "Only an admin can make this the family group."
GROUP_WRONG_PLACE_TEXT = "Send that in the channel of your server that should be the family group."
GROUP_REPLACE_TEXT = (
    "The family group is somewhere else now{named}. There's only one: should it be this channel "
    "instead?"
)
GROUP_KEPT_TEXT = "Okay, the family group stays where it is."
GROUP_CANT_WRITE_TEXT = (
    "I can't write in this channel. Let Themi see it, send messages and read its history, then "
    "send /familygroup again."
)
WRONG_TOKEN_TEXT = (
    "Discord doesn't accept Themi's bot token any more, so Themi has stopped trying there. An "
    "admin can make a new one in Discord's developer portal and paste it on Themi's Modules page."
)
REFUSED_TEXT = (
    "Discord closed Themi's connection for good, so Themi has stopped trying there. Its bot's "
    "settings in Discord's developer portal need a look, then restart Themi."
)
CANT_WRITE_TEXT = (
    "Discord won't let Themi write to {name}: they may have left the server Themi is in, or "
    "turned off direct messages from it. Themi uses their other chats meanwhile."
)

# How Discord's trouble is told to the admins: (what it's about, the words).
TellAdmins = Callable[[str, str], Awaitable[None]]


class DiscordChannel:
    first_number = DISCORD_FIRST
    group_setup = "add me to your Discord server, pick a channel for it, and"  # IN20a

    def __init__(
        self,
        store: AccountStore,
        api: DiscordApi,
        *,
        sleep: Sleep = asyncio.sleep,
        rng: random.Random | None = None,
    ) -> None:
        self.store = store
        self.db = store.db
        self.api = api
        self.handler: InboundHandler | None = None
        self.last_poll_at: datetime | None = None  # when the connection last brought anything
        self.tell_admins: TellAdmins | None = None  # the module's
        self.stopped_for_good: Callable[[str], None] | None = None  # the module's
        self.user_id = ""  # Themi's own account
        self.app_id = ""
        self.family_group = FamilyGroup(store.db)
        self.gateway = Gateway(api, self.receive, sleep=sleep, rng=rng)
        self._work: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()
        self._answers: set[asyncio.Task[None]] = set()
        self._pairing_failures: dict[str, list[datetime]] = {}
        self._refused_at: dict[int, datetime] = {}  # members Discord wouldn't let it write to
        quiet_chatty_libraries()  # httpx logs every request at INFO

    @classmethod
    def from_token(
        cls,
        store: AccountStore,
        token: Secret,
        *,
        base_url: str = DISCORD_API,
        sleep: Sleep = asyncio.sleep,
        **kwargs: Any,
    ) -> DiscordChannel:
        api = DiscordApi(token, base_url=base_url, sleep=sleep)
        return cls(store, api, sleep=sleep, **kwargs)

    # ----- lifecycle --------------------------------------------------------------------

    async def start(self) -> None:
        """Who Themi is there. A failure is left to `run`, which says what's wrong: the other
        surfaces start without it."""
        try:
            await self._who_am_i()
        except (DiscordError, Unreachable) as exc:
            log.warning("Discord isn't answering yet (%s)", exc)

    async def _who_am_i(self) -> None:
        app = await self.api.call("GET", "/applications/@me")
        self.app_id = str(app["id"])
        self.user_id = str((app.get("bot") or {}).get("id") or app["id"])

    async def stop(self) -> None:
        await asyncio.gather(*self._answers, return_exceptions=True)
        await self.api.close()

    async def run(self, stop: asyncio.Event | None = None) -> None:
        stop = stop or asyncio.Event()
        worker = asyncio.create_task(self._handle_all())
        try:
            await self.gateway.run(stop)
        except Refused as exc:
            words = WRONG_TOKEN_TEXT if exc.wrong_token else REFUSED_TEXT
            log.error("%s", exc)
            if self.stopped_for_good is not None:
                self.stopped_for_good(words)
            if self.tell_admins is not None:
                await self.tell_admins("stopped", words)
            await stop.wait()  # the rest of Themi carries on
        finally:
            await self._work.put(None)  # what has arrived is handled before stopping
            await worker

    async def _handle_all(self) -> None:
        while (event := await self._work.get()) is not None:
            try:
                await self.dispatch(*event)
            except Exception:
                log.exception("Failed handling a Discord %s; skipping it", event[0])

    # ----- inbound ----------------------------------------------------------------------

    async def receive(self, kind: str, data: dict[str, Any]) -> None:
        """What the connection brings: taps and commands acknowledged, and all of it queued."""
        self.last_poll_at = clock.now()
        if kind == "READY":
            self.user_id = str(data["user"]["id"])
            self.app_id = str(data["application"]["id"])
        elif kind == "INTERACTION_CREATE":
            answer = asyncio.create_task(self.acknowledge(data))
            self._answers.add(answer)
            answer.add_done_callback(self._answers.discard)
        if kind in self._HANDLED:
            await self._work.put((kind, data))

    async def dispatch(self, kind: str, data: dict[str, Any]) -> None:
        await self._HANDLED[kind](self, data)

    async def acknowledge(self, data: dict[str, Any]) -> None:
        """Tells Discord a tap or a command arrived; what comes of it follows."""
        if data.get("type") == A_TAP:
            answer: dict[str, Any] = {"type": 6}  # nothing to show yet
        elif data.get("type") == A_COMMAND:
            answer = {"type": 5, "data": {"flags": ONLY_THEY_SEE}}  # "Themi is thinking"
        else:
            return
        try:
            await self.api.call(
                "POST",
                f"/interactions/{data['id']}/{data['token']}/callback",
                answer,
                what="acknowledging",
                attempts=1,
            )
        except (DiscordError, Unreachable) as exc:
            log.warning("Couldn't acknowledge a Discord tap or command (%s)", exc)

    async def _on_ready(self, data: dict[str, Any]) -> None:
        """A fresh session: what was said while Themi was away, then who's in the group."""
        for chat in self.db.query("SELECT channel, last_seen FROM discord_chats"):
            try:
                missed = await self.api.call(
                    "GET",
                    f"/channels/{chat['channel']}/messages",
                    params={"after": chat["last_seen"], "limit": 100},
                )
            except (DiscordError, Unreachable) as exc:
                log.warning("Couldn't read what was missed in a Discord chat (%s)", exc)
                continue
            for message in sorted(missed, key=lambda m: int(m["id"])):
                if clock.now() - datetime.fromisoformat(message["timestamp"]) > MISSED_FOR:
                    continue
                group = self.family_group.is_family(chat["channel"], NAME)
                await self._on_message(message | ({"guild_id": "0"} if group else {}))
        await self._refresh_group()

    async def _on_message(self, message: dict[str, Any]) -> None:
        author = message.get("author") or {}
        user = str(author.get("id") or "")
        if not user or author.get("bot") or message.get("type", 0) not in WRITTEN:
            return
        if message.get("guild_id"):
            await self._on_group_message(message, user)
            return
        channel, number = int(message["channel_id"]), int(message["id"])
        text = discord_words.plain(str(message.get("content") or ""))
        member = self.store.member_by_identity(NAME, user)
        if member is None:
            await self._pair(user, channel, number, text)
            return
        if not self._first_time(channel, number, member, user):
            return
        self._written_to(member)
        await self._said(message, member, text)

    async def _said(
        self, message: dict[str, Any], member: Member, text: str, *, in_group: bool = False
    ) -> None:
        """Hand on what a member said: in words, in pictures or aloud."""
        channel, number = int(message["channel_id"]), int(message["id"])
        message_id = self.message_id(channel, number, member)
        replied = (message.get("message_reference") or {}).get("message_id")
        reply_to = self.message_id(channel, int(replied), member) if replied else None
        chat_id = channel if in_group else member.id
        voice = await self._voice(message)
        pictures = [] if voice is not None else await self._pictures(message)
        if voice is not None:
            words = "[voice note, group]" if in_group else "[voice note]"
            self.store.log_message(member.id, "in", words, "voice", message_id)
            event = InboundEvent("voice", member, chat_id, message_id, clock.now(), 0,
                                 voice=voice, reply_to_message_id=reply_to,
                                 in_group=in_group)  # fmt: skip
        elif pictures:
            logged = f"{PICTURE_LOG} {text}".strip()  # never the bytes
            self.store.log_message(member.id, "in", logged, "picture", message_id)
            for _ in pictures[1:]:  # each counts towards the daily cap (F34g)
                self.store.log_message(member.id, "in", PICTURE_LOG, "picture", message_id)
            event = InboundEvent(
                "picture",
                member,
                chat_id,
                message_id,
                clock.now(),
                0,
                text=text,
                picture=pictures[0],
                more_pictures=tuple(pictures[1:]),
                media_group=str(number) if len(pictures) > 1 else "",
                reply_to_message_id=reply_to,
                in_group=in_group,
            )
        elif text:
            kind = "group" if in_group else "chat"
            self.store.log_message(member.id, "in", text, kind, message_id)
            event = InboundEvent("text", member, chat_id, message_id, clock.now(), 0, text=text,
                                 reply_to_message_id=reply_to, in_group=in_group)  # fmt: skip
        else:
            return  # a sticker, or a file that's neither, with no words
        await self._hand_on(event)

    async def _voice(self, message: dict[str, Any]) -> VoiceNote | None:
        for i, f in enumerate(message.get("attachments") or []):
            kind = str(f.get("content_type") or "").split(";")[0]
            if not kind.startswith("audio/"):
                continue
            data = await self._download(message, i, MAX_VOICE_BYTES)
            if data is None:
                return None
            return VoiceNote(data, kind, int(f.get("duration_secs") or 0))
        return None

    async def _pictures(self, message: dict[str, Any]) -> list[Picture]:
        found = []
        for i, f in enumerate(message.get("attachments") or []):
            kind = str(f.get("content_type") or "").split(";")[0]
            if picture_like(kind) and (data := await self._download(message, i, MAX_PICTURE_BYTES)):
                found.append(Picture(data, kind))
        return found

    async def _download(self, message: dict[str, Any], which: int, limit: int) -> bytes | None:
        """The message's file number `which`. Its address runs out after a day or so: then the
        message is read again for a new one."""
        f = message["attachments"][which]
        if int(f.get("size") or 0) > limit:
            log.info("Skipping a %s-byte Discord file (too large)", f.get("size"))
            return None
        try:
            try:
                return await self.api.download(str(f["url"]), limit)
            except DiscordError:
                path = f"/channels/{message['channel_id']}/messages/{message['id']}"
                files = (await self.api.call("GET", path)).get("attachments") or []
                again = next((a for a in files if a["id"] == f["id"]), None)
                return await self.api.download(str(again["url"]), limit) if again else None
        except Exception as exc:
            log.warning("Couldn't download a Discord file (%s)", type(exc).__name__)
            return None

    async def _on_reaction(self, data: dict[str, Any], *, taken_back: bool = False) -> None:
        user = str(data.get("user_id") or "")
        if data.get("guild_id") or user == self.user_id:
            return
        member = self.store.member_by_identity(NAME, user)
        if member is None:
            return
        emoji = data.get("emoji") or {}
        name = str(emoji.get("name") or "")
        shown = f":{name}:" if emoji.get("id") else discord_words.emoji_for(name)
        message_id = self.message_id(int(data["channel_id"]), int(data["message_id"]), member)
        if not taken_back:
            self.store.log_message(member.id, "in", f"[reacted {shown}]", "reaction", message_id)
        reaction = Reaction(
            () if taken_back else (shown,), message_id, (shown,) if taken_back else ()
        )
        await self._hand_on(
            InboundEvent(
                "reaction", member, member.id, message_id, clock.now(), 0, reaction=reaction
            )
        )

    async def _on_reaction_gone(self, data: dict[str, Any]) -> None:
        await self._on_reaction(data, taken_back=True)

    async def _on_interaction(self, data: dict[str, Any]) -> None:
        if data.get("type") == A_TAP:
            await self._on_tap(data)
        elif data.get("type") == A_COMMAND:
            await self._on_command(data)

    async def _on_tap(self, data: dict[str, Any]) -> None:
        user = _who(data)
        member = self.store.member_by_identity(NAME, user)
        if member is None:
            log.info("Ignoring a button tap from Discord user %s, who isn't paired", user)
            return
        channel = int(data["channel_id"])
        pressed = str((data.get("data") or {}).get("custom_id") or "")
        if pressed.startswith(GROUP_BUTTON):
            await self._on_group_button(data, member, pressed.removeprefix(GROUP_BUTTON))
            return
        tap = claim(self.db, pressed, member)
        if not isinstance(tap, Tap):
            words = NOT_YOURS_TEXT if tap == "not yours" else ALREADY_HANDLED_TEXT
            await self._whisper(data, words)
            return
        message_id = self.message_id(channel, int(data["message"]["id"]), member)
        self.store.log_message(member.id, "in", f"[tapped: {tap.label}]", "button", message_id)
        in_group = self.family_group.is_family(channel, NAME)
        if in_group:
            self.family_group.joined(member.id)
        await self._hand_on(
            InboundEvent(
                "button",
                member,
                channel if in_group else member.id,
                message_id,
                clock.now(),
                0,
                button=ButtonPress(tap.label, tap.kind, tap.payload, message_id),
                in_group=in_group,
            )
        )

    async def _on_command(self, data: dict[str, Any]) -> None:
        """`/pause`, from the menu: said as if they'd typed it. The answer is an ordinary
        message, so the "thinking" line goes once it's there."""
        member = self.store.member_by_identity(NAME, _who(data))
        if member is None:
            await self._answer_command(data, NOT_PAIRED_TEXT)
            return
        said = data.get("data") or {}
        words = " ".join(str(o.get("value") or "") for o in said.get("options") or []).strip()
        channel = int(data["channel_id"])
        in_server = bool(data.get("guild_id"))
        in_group = in_server and self.family_group.is_family(channel, NAME)
        if said.get("name") == GROUP_COMMAND and (in_server or words):
            await self._group_command(data, member, words.lower())
            return
        if in_server and not in_group:
            await self._answer_command(data, NOT_HERE_TEXT)
            return
        text = f"/{said.get('name')} {words}".strip()
        self.store.log_message(member.id, "in", text, "group" if in_group else "chat", None)
        try:
            await self._hand_on(
                InboundEvent(
                    "text",
                    member,
                    channel if in_group else member.id,
                    None,
                    clock.now(),
                    0,
                    text=text,
                    in_group=in_group,
                )
            )
        finally:
            await self._interaction(data, "DELETE", "/messages/@original")

    async def _answer_command(self, data: dict[str, Any], text: str) -> None:
        """A line only they see, in place of "thinking"."""
        await self._interaction(data, "PATCH", "/messages/@original", {"content": text})

    async def _whisper(self, data: dict[str, Any], text: str) -> None:
        """A line only they see (the answer to a tap that doesn't count)."""
        await self._interaction(data, "POST", "", {"content": text, "flags": ONLY_THEY_SEE})

    async def _interaction(
        self, data: dict[str, Any], method: str, path: str, body: Any = None
    ) -> None:
        """An answer to a tap or a command, through its own short-lived address."""
        app = data.get("application_id") or self.app_id
        try:
            await self.api.call(
                method, f"/webhooks/{app}/{data['token']}{path}", body, what="answering a tap"
            )
        except (DiscordError, Unreachable) as exc:
            log.warning("Couldn't answer a Discord tap or command (%s)", exc)

    async def _hand_on(self, event: InboundEvent) -> None:
        if self.handler is None:
            raise RuntimeError("DiscordChannel.handler must be set before receiving")
        await self.handler.handle(event, self)

    # ----- chats ------------------------------------------------------------------------

    def _first_time(
        self, channel: int, message: int, member: Member | None, user: str | None = None
    ) -> bool:
        """Whether this message is newer than the last one handled in its chat, noting it."""
        seen = self.db.scalar("SELECT last_seen FROM discord_chats WHERE channel = ?", (channel,))
        if seen is not None and message <= int(seen):
            return False
        self._note_chat(channel, member, user, message)
        return True

    def _note_chat(
        self, channel: int, member: Member | None, user: str | None, last_seen: int
    ) -> None:
        if member is not None:  # their chat with an account they had before
            self.db.execute(
                "DELETE FROM discord_chats WHERE member_id = ? AND channel != ?",
                (member.id, channel),
            )
        self.db.execute(
            "INSERT INTO discord_chats (channel, member_id, user_id, last_seen) "
            "VALUES (?, ?, ?, ?) ON CONFLICT (channel) DO UPDATE SET "
            "member_id = excluded.member_id, user_id = excluded.user_id, "
            "last_seen = MAX(last_seen, excluded.last_seen)",
            (channel, member.id if member else None, user, last_seen),
        )

    async def _dm(self, member: Member) -> int:
        """Their direct messages with Themi (opened once, then remembered)."""
        user = self.store.identity(member.id, NAME)
        if user is None:
            raise ValueError(f"{member.name} hasn't paired with Discord yet")
        row = self.db.one(
            "SELECT channel FROM discord_chats WHERE member_id = ? AND user_id = ?",
            (member.id, user),
        )
        if row is not None:
            return int(row["channel"])
        opened = await self.api.call("POST", "/users/@me/channels", {"recipient_id": user})
        channel = int(opened["id"])
        self._note_chat(channel, member, user, int(opened.get("last_message_id") or 0))
        return channel

    def can_reach(self, member: Member) -> bool:
        """False while Discord refuses what Themi writes to them: the next surface has it."""
        at = self._refused_at.get(member.id)
        return at is None or clock.now() - at > TRY_AGAIN_AFTER

    def _unreachable(self) -> dict[str, str]:
        return json.loads(remembered(self.db, UNREACHABLE_KEY) or "{}")

    async def _refused(self, member: Member) -> None:
        self._refused_at[member.id] = clock.now()
        known = self._unreachable()
        if str(member.id) in known:
            return  # said already
        remember(self.db, UNREACHABLE_KEY,
                 json.dumps(known | {str(member.id): to_utc_iso(clock.now())}))  # fmt: skip
        log.warning("Discord won't let Themi write to member %s", member.id)
        if self.tell_admins is not None:
            await self.tell_admins(
                f"unreachable:{member.id}", CANT_WRITE_TEXT.format(name=member.name)
            )

    def _written_to(self, member: Member) -> None:
        """They wrote, or a message got through: they can be reached."""
        self._refused_at.pop(member.id, None)
        known = self._unreachable()
        if known.pop(str(member.id), None) is not None:
            remember(self.db, UNREACHABLE_KEY, json.dumps(known))

    # ----- pairing ----------------------------------------------------------------------

    async def _pair(self, user: str, channel: int, message: int, text: str) -> None:
        if self._pairing_blocked(user):
            log.info("Ignoring Discord user %s (too many wrong codes)", user)
            return
        member, words = None, NOT_PAIRED_TEXT
        if CODE.match(text):
            words = BAD_CODE_TEXT
            with suppress(InviteError):
                member = self.store.redeem_invite(text, user, channel=NAME)
        if member is None:
            self._pairing_failures.setdefault(user, []).append(clock.now())
            log.info("Ignoring a message from Discord user %s, who isn't paired", user)
            await self._post(channel, words)
            return
        log.info("Paired Discord user %s with member %s", user, member.id)
        member = self.store.get_member(member.id)
        self._first_time(channel, message, member, user)
        words = PAIRED_TEXT.format(name=member.name)
        sent = await self._post(channel, words)
        self.store.log_message(member.id, "out", words, "system",
                               self.message_id(channel, sent, member))  # fmt: skip

    def _pairing_blocked(self, user: str) -> bool:
        cutoff = clock.now() - PAIRING_WINDOW
        recent = [t for t in self._pairing_failures.get(user, []) if t > cutoff]
        self._pairing_failures[user] = recent
        return len(recent) >= PAIRING_FAILURE_LIMIT

    # ----- the household's group --------------------------------------------------------

    async def _on_group_message(self, message: dict[str, Any], user: str) -> None:
        """Said in the server: handled when it's in the linked group, by a member, and meant
        for Themi. Nothing else is, and never what anyone wrote is logged."""
        channel, number = int(message["channel_id"]), int(message["id"])
        if not self.family_group.is_family(channel, NAME):
            return
        if not self._first_time(channel, number, None):
            return
        member = self.store.member_by_identity(NAME, user)
        if member is None:
            log.info("Ignoring a family group message from Discord user %s, not a member", user)
            return
        self.family_group.joined(member.id)
        if self.user_id not in {str(m.get("id")) for m in message.get("mentions") or []}:
            log.debug("A family group message from member %s, not meant for Themi", member.id)
            return
        text = discord_words.plain(str(message.get("content") or ""))
        await self._said(message, member, text.lstrip(",:;- ").strip(), in_group=True)

    async def _group_command(self, data: dict[str, Any], member: Member, words: str) -> None:
        """`/familygroup` in a channel makes it the household's group; "off" unlinks it."""
        channel = int(data["channel_id"])
        if not data.get("guild_id"):
            await self._answer_command(data, GROUP_WRONG_PLACE_TEXT)
        elif not member.is_admin:
            await self._answer_command(data, at_home(self.store, GROUP_ADMIN_ONLY_TEXT))
        elif words in ("off", "unlink", "stop"):
            linked = self.family_group.is_family(channel, NAME)
            if linked:
                self._unlink_group(channel)
                log.info("Member %s unlinked the family group", member.id)
            answer = GROUP_UNLINKED_TEXT if linked else GROUP_NOT_LINKED_TEXT
            await self._answer_command(data, at_home(self.store, answer))
        else:
            now = self.family_group.get()
            if now is None or self.family_group.is_family(channel, NAME):
                await self._link_group(data, member)
                return
            asked = GROUP_REPLACE_TEXT.format(named=f" ({now.title})" if now.title else "")
            choices = [("Yes, this one", "yes"), ("No, leave it", "no")]
            row = [
                {"type": 2, "style": 2, "label": label, "custom_id": GROUP_BUTTON + answer}
                for label, answer in choices
            ]
            await self._interaction(
                data,
                "PATCH",
                "/messages/@original",
                {
                    "content": at_home(self.store, asked),
                    "components": [{"type": 1, "components": row}],
                },
            )

    async def _on_group_button(self, data: dict[str, Any], member: Member, answer: str) -> None:
        if not member.is_admin:
            await self._whisper(data, at_home(self.store, GROUP_ADMIN_ONLY_TEXT))
        elif answer == "yes" and data.get("guild_id"):
            await self._link_group(data, member)
        else:
            await self._interaction(
                data,
                "PATCH",
                "/messages/@original",
                {"content": at_home(self.store, GROUP_KEPT_TEXT), "components": []},
            )

    async def _link_group(self, data: dict[str, Any], member: Member) -> None:
        channel = int(data["channel_id"])
        you_all = together(self.store).you_all
        words = at_home(self.store, GROUP_LINKED_TEXT.format(you_all=you_all))
        try:
            sent = await self._post(channel, words)
        except DiscordError as exc:
            log.info("Can't write in the Discord channel to link (%s)", exc)
            await self._interaction(
                data,
                "PATCH",
                "/messages/@original",
                {"content": GROUP_CANT_WRITE_TEXT, "components": []},
            )
            return
        title = str((data.get("channel") or {}).get("name") or "")
        self.db.execute("DELETE FROM discord_chats WHERE member_id IS NULL")
        self.family_group.link(channel, title, member, channel=NAME)
        self._note_chat(channel, None, None, sent)
        log.info("Member %s linked Discord channel %s as the family group", member.id, channel)
        self.store.log_message(member.id, "out", words, "system",
                               self.message_id(channel, sent, member))  # fmt: skip
        await self._interaction(data, "DELETE", "/messages/@original")
        await self._refresh_group()

    def _unlink_group(self, channel: int) -> None:
        self.family_group.unlink()
        self.db.execute("DELETE FROM discord_chats WHERE channel = ?", (channel,))

    async def _refresh_group(self) -> None:
        """Who's in the group: the paired people who are in the server and can see the
        channel. On any doubt they stay as they were."""
        channel_id = self.family_group.chat_id(NAME)
        if channel_id is None:
            return
        try:
            channel = await self.api.call("GET", f"/channels/{channel_id}")
            guild = await self.api.call("GET", f"/guilds/{channel['guild_id']}")
        except (DiscordError, Unreachable) as exc:
            log.warning("Couldn't see who's in the Discord group (%s)", exc)
            return
        for member in self.store.list_members():
            user = self.store.identity(member.id, NAME)
            try:
                person = (
                    await self.api.call("GET", f"/guilds/{guild['id']}/members/{user}")
                    if user
                    else None
                )
            except DiscordError as exc:
                if exc.status != 404:
                    continue
                person = None
            except Unreachable:
                continue
            if user and person is not None and can_see(guild, channel, person, user):
                self.family_group.joined(member.id)
            else:
                self.family_group.left(member.id)

    async def _on_server_change(self, data: dict[str, Any]) -> None:
        """A channel's rules, or a role's, changed: some may see the group now, or not."""
        if "permission_overwrites" in data and not self.family_group.is_family(
            int(data["id"]), NAME
        ):
            return  # another channel
        await self._refresh_group()

    async def _on_channel_gone(self, data: dict[str, Any]) -> None:
        if self.family_group.is_family(int(data["id"]), NAME):
            self._unlink_group(int(data["id"]))
            log.warning("The family group's Discord channel was deleted; it's unlinked")

    # ----- outbound ---------------------------------------------------------------------

    async def _post(self, channel: int, text: str) -> int:
        """A message straight to a chat, outside the outbox (pairing, the group's setup)."""
        sent = await self._create(channel, discord_words.body(discord_words.parts(text)[0]))
        return int(sent["id"])

    async def _create(
        self, channel: int, body: dict[str, Any], file: tuple[str, bytes] | None = None
    ) -> dict[str, Any]:
        """A new message. Its one-time value stops a retry from posting it twice."""
        body = {**body, "nonce": secrets.token_hex(12), "enforce_nonce": True}
        return await self.api.call(
            "POST", f"/channels/{channel}/messages", body, file=file, sends=True
        )

    async def _send(
        self,
        member: Member,
        channel: int,
        bodies: list[dict[str, Any]],
        file: tuple[str, bytes] | None = None,
    ) -> int:
        """The messages, in order, the file on the last; Themi's number for the last."""
        earlier: list[int] = []
        sent: dict[str, Any] = {}
        to_them = not self.family_group.is_family(channel, NAME)
        try:
            for i, body in enumerate(bodies):
                last = i == len(bodies) - 1
                sent = await self._create(channel, body, file if last else None)
                if not last:
                    earlier.append(int(sent["id"]))
        except DiscordError as exc:
            if to_them and exc.code in (NO_SHARED_SERVER, NO_DIRECT_MESSAGES):
                await self._refused(member)
            raise
        if to_them:
            self._written_to(member)
        message_id = self.message_id(channel, int(sent["id"]), member)
        for part in earlier:
            self.message_id(channel, part, member, part_of=message_id)
        return message_id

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
        """A message (with buttons, on its last part) to them, or to the group (`chat_id`)."""
        channel = chat_id if chat_id is not None else await self._dm(member)
        group_id, tokens = store_tokens(self.db, member, buttons, anyone=anyone)
        bodies = [discord_words.body(p) for p in discord_words.parts(text)]
        bodies[-1]["components"] = discord_words.button_components(buttons, tokens)
        if not link_preview and len(bodies) == 1 and bodies[0]["content"]:
            bodies[0]["flags"] = discord_words.NO_PREVIEWS
        try:
            message_id = await self._send(member, channel, bodies)
        except MaybeSent:  # F49a: in the chat's history all the same, with no id
            self.store.log_message(member.id, "out", text, kind)
            raise
        note_message(self.db, group_id, message_id)
        self.store.log_message(member.id, "out", text, kind, message_id)
        return message_id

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
        """Replace a message's text and buttons (none given removes them)."""
        await self._edit(member, message_id, text, buttons, anyone=anyone)

    async def _edit(
        self,
        member: Member,
        message_id: int,
        text: str,
        buttons: Sequence[Button],
        *,
        anyone: bool,
    ) -> None:
        found = self.where(message_id)
        if found is None:
            raise ValueError(f"no Discord message {message_id}")
        channel, last = found
        rows = self.db.query(
            "SELECT id, message FROM discord_messages WHERE part_of = ? ORDER BY message",
            (message_id,),
        )
        parts = discord_words.parts(text)
        room = len(rows) + 1
        if len(parts) > room:  # there's no room for another message among those already sent
            parts = parts[:room]
            parts[-1] = f"{parts[-1][: discord_words.EMBED_LIMIT - 2].rstrip(chr(92))}…"
        spare = rows[: room - len(parts)]
        for row in spare:
            await self.api.call("DELETE", f"/channels/{channel}/messages/{row['message']}")
            self.db.execute("DELETE FROM discord_messages WHERE id = ?", (row["id"],))
        numbers = [int(r["message"]) for r in rows[len(spare) :]] + [last]
        group_id, tokens = store_tokens(self.db, member, buttons, anyone=anyone)
        for number, part in zip(numbers, parts, strict=True):
            row = discord_words.button_components(buttons, tokens) if number == last else []
            await self.api.call(
                "PATCH",
                f"/channels/{channel}/messages/{number}",
                discord_words.body(part, row),
            )
        note_message(self.db, group_id, message_id)
        self.store.log_message(member.id, "out", text, "edit", message_id)

    def caption_limit(self, member: Member) -> int:
        """DC4: how much goes on a picture's own message."""
        return discord_words.CONTENT_LIMIT

    async def edit_caption(
        self,
        member: Member,
        message_id: int,
        caption: str,
        buttons: Sequence[Button] = (),
        *,
        anyone: bool = False,
    ) -> None:
        """A picture's words are its message's: an edit leaves the picture there."""
        await self._edit(member, message_id, caption, buttons, anyone=anyone)

    async def send_photo(
        self,
        member: Member,
        photo: bytes,
        caption: str = "",
        *,
        kind: str = "photo",
        buttons: Sequence[Button] = (),
    ) -> int:
        name = "picture.png" if photo[:8] == b"\x89PNG\r\n\x1a\n" else "picture.jpg"
        return await self._send_file(
            member, (name, photo), caption, kind, f"[picture] {caption}", buttons
        )

    async def send_document(
        self, member: Member, data: bytes, filename: str, caption: str = "", *,
        kind: str = "document",
    ) -> int:  # fmt: skip
        return await self._send_file(
            member, (filename, data), caption, kind, f"[file {filename}] {caption}"
        )

    async def _send_file(
        self,
        member: Member,
        file: tuple[str, bytes],
        caption: str,
        kind: str,
        logged: str,
        buttons: Sequence[Button] = (),
    ) -> int:
        if len(file[1]) > MAX_FILE_BYTES:
            raise ValueError(f"{file[0]} is too large for Discord ({len(file[1])} bytes)")
        group = self.family_group.chat_id(NAME) if replies_to_group(member) else None
        channel = group if group is not None else await self._dm(member)
        group_id, tokens = store_tokens(self.db, member, buttons)
        parts = discord_words.parts(caption) if caption else [""]
        bodies = [discord_words.body(p) for p in parts]
        bodies[-1]["components"] = discord_words.button_components(buttons, tokens)
        try:
            message_id = await self._send(member, channel, bodies, file)
        except MaybeSent:  # F49a
            self.store.log_message(member.id, "out", logged.strip(), kind)
            raise
        note_message(self.db, group_id, message_id)
        self.store.log_message(member.id, "out", logged.strip(), kind, message_id)
        return message_id

    async def react(self, member: Member, message_id: int, emoji: str) -> None:
        found = self.where(message_id)
        if found is None:
            return
        channel, number = found
        path = f"/channels/{channel}/messages/{number}/reactions/{quote(emoji)}/@me"
        try:
            await self.api.call("PUT", path)
        except DiscordError as exc:  # Discord's pages don't say a bot may, in a direct message
            log.info("Couldn't react on Discord (%s)", exc)

    @asynccontextmanager
    async def typing(self, member: Member) -> AsyncIterator[None]:
        """Show that Themi is typing for as long as the block runs, where the answer goes."""
        group = self.family_group.chat_id(NAME) if replies_to_group(member) else None

        answered = asyncio.Event()

        async def keep_typing() -> None:
            with suppress(DiscordError, Unreachable, ValueError):
                channel = group if group is not None else await self._dm(member)
                while not answered.is_set():
                    await self.api.call("POST", f"/channels/{channel}/typing", attempts=1)
                    with suppress(TimeoutError):
                        await asyncio.wait_for(answered.wait(), TYPING_REFRESH_SECONDS)

        task = asyncio.create_task(keep_typing())
        self._answers.add(task)
        task.add_done_callback(self._answers.discard)
        try:
            yield
        finally:
            # Told, not cancelled: a cancel that lands inside a web request can be lost, and
            # it would type on. The request under way ends on its own.
            answered.set()

    async def publish_commands(self, commands: Sequence[tuple[str, str]]) -> None:
        """Themi's commands as Discord's own, each with room for words after it."""
        menu = [
            {
                "name": name,
                "description": (about or name)[:100],
                "type": 1,
                "contexts": [0, 1],  # in the server, and in direct messages with Themi
                "options": [{"type": 3, "name": "words", "description": "Anything to add"}],
            }
            for name, about in commands
            if COMMAND_NAME.match(name)
        ][:100]
        try:
            if not self.app_id:
                await self._who_am_i()
            await self.api.call("PUT", f"/applications/{self.app_id}/commands", menu)
        except (DiscordError, Unreachable) as exc:  # the other surfaces' menus still go out
            log.warning("Couldn't publish Themi's commands to Discord (%s)", exc)

    # ----- ids --------------------------------------------------------------------------

    def message_id(
        self,
        channel: int,
        message: int,
        member: Member | None = None,
        *,
        part_of: int | None = None,
    ) -> int:
        """Themi's number for a Discord message, made the first time it's seen. A part of a
        long message has the whole's."""
        row = self.db.one(
            "SELECT id, part_of FROM discord_messages WHERE channel = ? AND message = ?",
            (channel, message),
        )
        if row is not None:
            return int(row["part_of"] or row["id"])
        highest = self.db.scalar("SELECT MAX(id) FROM discord_messages") or 0
        return self.db.execute(
            "INSERT INTO discord_messages (id, channel, message, part_of, member_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                max(int(highest), DISCORD_FIRST) + 1,
                channel,
                message,
                part_of,
                member.id if member else None,
                to_utc_iso(clock.now()),
            ),
        )

    def where(self, message_id: int) -> tuple[int, int] | None:
        """The chat and Discord's number of a message, by Themi's."""
        row = self.db.one(
            "SELECT channel, message FROM discord_messages WHERE id = ?", (message_id,)
        )
        return (int(row["channel"]), int(row["message"])) if row is not None else None

    # What's queued, and what handles each.
    _HANDLED: ClassVar[dict[str, Callable[[Any, dict[str, Any]], Awaitable[None]]]] = {
        "READY": _on_ready,
        "MESSAGE_CREATE": _on_message,
        "MESSAGE_REACTION_ADD": _on_reaction,
        "MESSAGE_REACTION_REMOVE": _on_reaction_gone,
        "INTERACTION_CREATE": _on_interaction,
        "CHANNEL_UPDATE": _on_server_change,
        "GUILD_ROLE_UPDATE": _on_server_change,
        "CHANNEL_DELETE": _on_channel_gone,
    }


def _who(data: dict[str, Any]) -> str:
    """Whose tap or command it is: `user` in direct messages, `member` in a server."""
    user = data.get("user") or (data.get("member") or {}).get("user") or {}
    return str(user.get("id") or "")
