"""Telegram, in long-polling mode, through python-telegram-bot's `Bot`.

Themi runs its own polling loop rather than PTB's `Application` so the update
offset is stored in the database: after a restart nothing is processed twice.
An update counts as handled once the handler returns (or fails; a failing
update is logged and skipped, never retried forever).

Who may talk to the bot:
- A paired member: their Telegram user id is on their member record.
- Anyone sending `/start <invite code>`: the pairing attempt. Five wrong
  codes in an hour and that account is ignored for the rest of the hour.
- Everyone else is ignored. Only their Telegram user id is logged, never
  what they wrote.

Groups (34b): only the family group, once an admin links it by sending /familygroup there
(`themi.channels.family_group`). In it, only family members' messages meant for Themi are
handled: a command, a mention of the bot, a message starting with Themi's name ("Themi,
...", F27), or a Reply to one of Themi's messages. Every other group is ignored, apart from
an admin's /familygroup. With the bot's group privacy mode on (@BotFather's default),
Telegram itself sends only commands and Replies, so the link message and a warning at
start say so (bug #143).
"""

from __future__ import annotations

import asyncio
import logging
import os
import random
import re
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta
from typing import Any

# Opt in to PTB's timedelta time periods now (they become the default in a
# future major version); `_seconds` handles both forms either way.
os.environ.setdefault("PTB_TIMEDELTA", "1")

import httpx
import telegram
from telegram import (
    BotCommand,
    CallbackQuery,
    ChatMember,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    Message,
    MessageReactionUpdated,
    ReactionTypeEmoji,
    Update,
    WebAppInfo,
)
from telegram.constants import ChatAction, ChatType
from telegram.error import (
    BadRequest,
    Conflict,
    NetworkError,
    RetryAfter,
    TelegramError,
    TimedOut,
)
from telegram.request import HTTPXRequest

from themi import clock
from themi.accounts import AccountStore, InviteError, Member
from themi.accounts.at_home import at_home
from themi.accounts.together import together
from themi.channels import kinds
from themi.channels.buttons import (  # SL3: shared with Slack; the names stay importable here
    ALREADY_HANDLED_TEXT,
    NOT_YOURS_TEXT,
    Tap,
    button_rows,
    claim,
    note_message,
    store_tokens,
)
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
from themi.channels.family_group import TELEGRAM, FamilyGroup, replies_to_group
from themi.channels.mini_app import INIT_DATA_MAX_AGE, check_init_data
from themi.http import tls
from themi.logs import quiet_chatty_libraries
from themi.storage.meta import remember, remembered
from themi.storage.secrets import Secret

log = logging.getLogger(__name__)

ALLOWED_UPDATES = ["message", "callback_query", "message_reaction"]
OFFSET_KEY = "telegram.offset"
PAIRING_FAILURE_LIMIT = 5
PAIRING_WINDOW = timedelta(hours=1)
TYPING_REFRESH_SECONDS = 4.5  # Telegram shows "typing" for about 5 s per action
CAPTION_LIMIT = 1024  # DC4: the longest caption under a picture
MAX_VOICE_BYTES = 20 * 1024 * 1024  # bots can't download larger files anyway
PICTURE_LOG = "[a picture]"

PAIRED_TEXT = "Hi {name}! This chat is now connected to Themi."
ALREADY_PAIRED_TEXT = "You're already connected. Nothing more to set up here."
BAD_CODE_TEXT = "That code didn't work. An admin can make a fresh one with `themi invite`."
LINK_COMMAND = "/familygroup"
GROUP_LINKED_TEXT = (
    "This is the family group now. Here I only read messages meant for me (start with "
    '"Themi", mention me, reply to me, or use a command), and only from the family. I\'ll '
    "ask questions for {you_all} here, at times that suit {you_all}."
)
# Bug #143: with the bot's group privacy mode on, Telegram sends it only commands and
# Replies to its own messages from a group, so a mention or "Themi, ..." never arrives.
GROUP_LINKED_PRIVACY_TEXT = (
    "This is the family group now. I'll ask questions for {you_all} here, at times that "
    "suit {you_all}. For now Telegram only shows me replies to my messages and commands here, so "
    "reply to one of mine to talk to me. To talk to me by name too, an admin turns off my "
    "group privacy: in @BotFather send /setprivacy, pick me, choose Disable, then remove me "
    "from this group and add me back."
)
GROUP_UNLINKED_TEXT = "This isn't the family group any more. I'll stay quiet here."
GROUP_NOT_LINKED_TEXT = "This group wasn't the family group."
GROUP_ADMIN_ONLY_TEXT = "Only an admin can make this the family group."
GROUP_CHATS = (ChatType.GROUP, ChatType.SUPERGROUP)
PRIVACY_WARNING = (
    "Telegram hides most family group messages from Themi: the bot's group privacy mode is "
    "on, so only commands and Replies to Themi arrive. To fix: in @BotFather send "
    "/setprivacy, pick the bot, choose Disable, then remove the bot from the group and add "
    "it back."
)
# "Themi, ...", "hey Themi ...": the name first means the message is for Themi (F27).
# "Themis" or "Themi's list" don't count, and nor does the name later in a sentence.
NAME_FIRST = re.compile(
    r"^\s*(?:(?:hey|hi|hello|ok|okay)\s+)?themi\b(?![\'\u2019])[\s,:;!?.\-]*", re.IGNORECASE
)


class TelegramChannel:
    group_setup = "make a Telegram group with the family, add me to it, and"  # IN20a

    def __init__(
        self,
        bot: telegram.Bot,
        store: AccountStore,
        handler: InboundHandler | None,
        *,
        poll_timeout: int = 30,
        sleep: Any = asyncio.sleep,
        rng: random.Random | None = None,
    ) -> None:
        self.bot = bot
        self.store = store
        self.handler = handler
        self.poll_timeout = poll_timeout
        self._sleep = sleep
        self._rng = rng or random.Random()
        self._pairing_failures: dict[int, list[datetime]] = {}
        self.family_group = FamilyGroup(store.db)
        self.last_poll_at: datetime | None = None  # for /health
        # PTB logs whole updates (what people write) at DEBUG, and httpx logs
        # request URLs, which contain the bot token, at INFO.
        quiet_chatty_libraries()

    def web_app_user(self, init_data: str, max_age: timedelta = INIT_DATA_MAX_AGE) -> int | None:
        """The Telegram user a Mini App's `initData` is for, if it's genuine and fresh (BD3a)."""
        return check_init_data(init_data, self.bot.token, clock.now(), max_age)

    @classmethod
    def from_token(
        cls,
        token: Secret,
        store: AccountStore,
        handler: InboundHandler | None,
        *,
        base_url: str | None = None,
        base_file_url: str | None = None,
        poll_timeout: int = 30,
        **kwargs: Any,
    ) -> TelegramChannel:
        options: dict[str, Any] = {}
        if base_url:
            options["base_url"] = base_url
        if base_file_url:
            options["base_file_url"] = base_file_url
        bot = telegram.Bot(
            token.reveal(),
            request=HTTPXRequest(read_timeout=20, httpx_kwargs={"verify": tls()}),
            # Long polls hold the connection open for up to poll_timeout seconds.
            get_updates_request=HTTPXRequest(
                read_timeout=poll_timeout + 10, httpx_kwargs={"verify": tls()}
            ),
            **options,
        )
        return cls(bot, store, handler, poll_timeout=poll_timeout, **kwargs)

    # ----- lifecycle ----------------------------------------------------------

    async def start(self) -> None:
        await self.bot.initialize()
        # Polling and webhooks are exclusive; make sure no webhook is left over.
        await self.bot.delete_webhook(drop_pending_updates=False)
        if self.family_group.chat_id(TELEGRAM) is not None and not self._reads_group_messages():
            log.warning(PRIVACY_WARNING)

    def _reads_group_messages(self) -> bool:
        """Does Telegram send the bot every group message (group privacy mode off)?"""
        try:
            return bool(self.bot.can_read_all_group_messages)
        except RuntimeError:  # not initialized (unit tests that skip start())
            return True

    async def stop(self) -> None:
        await self.bot.shutdown()

    async def run(self, stop: asyncio.Event | None = None) -> None:
        """Poll until `stop` is set, backing off after errors.

        Stopping during a long poll returns at once: nothing was handled yet,
        and the stored offset means Telegram redelivers those updates later.
        Stopping while a batch is being handled lets the batch finish.
        """
        stop = stop or asyncio.Event()
        failures = 0
        while not stop.is_set():
            try:
                updates = await self._fetch_unless_stopped(stop)
                if updates is None:
                    return
                await self._handle_batch(updates)
                failures = 0
            except RetryAfter as exc:
                await self._sleep(_seconds(exc))
            except (NetworkError, Conflict) as exc:
                # Conflict: another poller is using this token (e.g. an old instance).
                failures += 1
                wait = self._rng.uniform(0, min(60.0, 2.0**failures))
                log.warning(
                    "Telegram polling failed (%s); retrying in %.1fs", type(exc).__name__, wait
                )
                await self._sleep(wait)

    async def poll_once(self) -> int:
        """Fetch and handle one batch of updates. Returns how many were handled."""
        return await self._handle_batch(await self._fetch())

    async def _fetch(self) -> tuple[Update, ...]:
        updates = await self.bot.get_updates(
            offset=self._offset(), timeout=self.poll_timeout, allowed_updates=ALLOWED_UPDATES
        )
        self.last_poll_at = clock.now()
        return updates

    async def _fetch_unless_stopped(self, stop: asyncio.Event) -> tuple[Update, ...] | None:
        fetch = asyncio.ensure_future(self._fetch())
        stopped = asyncio.ensure_future(stop.wait())
        done, _ = await asyncio.wait({fetch, stopped}, return_when=asyncio.FIRST_COMPLETED)
        if fetch in done:
            stopped.cancel()
            return fetch.result()
        fetch.cancel()
        with suppress(asyncio.CancelledError, TelegramError):
            await fetch
        return None

    async def _handle_batch(self, updates: tuple[Update, ...]) -> int:
        offset = self._offset()
        fresh = [u for u in updates if offset is None or u.update_id >= offset]
        for group in _albums(fresh):
            first, *rest = group
            try:
                if rest:  # F34mb: an album's pictures, one update each, are one message
                    assert first.message is not None
                    await self._on_message(
                        first.update_id, first.message, album=[u.message for u in rest]
                    )
                else:
                    await self._process(first)
            except Exception:
                log.exception("Failed handling Telegram update %s; skipping it", first.update_id)
            self._save_offset(group[-1].update_id + 1)
        return len(updates)

    def _offset(self) -> int | None:
        kept = remembered(self.store.db, OFFSET_KEY)
        return None if kept is None else int(kept)

    def _save_offset(self, offset: int) -> None:
        remember(self.store.db, OFFSET_KEY, str(offset))

    # ----- inbound ------------------------------------------------------------

    async def _process(self, update: Update) -> None:
        if update.message is not None:
            await self._on_message(update.update_id, update.message)
        elif update.callback_query is not None:
            await self._on_button(update.update_id, update.callback_query)
        elif update.message_reaction is not None:
            await self._on_reaction(update.update_id, update.message_reaction)

    async def _on_message(
        self, update_id: int, message: Message, album: Sequence[Message | None] = ()
    ) -> None:
        user = message.from_user
        if user is None:
            return
        if message.chat.type in GROUP_CHATS:
            await self._on_group_message(update_id, message)
            return
        if message.chat.type != ChatType.PRIVATE:
            log.info("Ignoring a %s chat message (chat %s)", message.chat.type, message.chat.id)
            return
        text = message.text or ""
        if text.startswith("/start"):
            await self._pair(user.id, message.chat.id, text.removeprefix("/start").strip())
            return
        member = self.store.member_by_telegram(user.id)
        if member is None:
            log.info("Ignoring a message from unknown Telegram user %s", user.id)
            return

        voice = await self._download_voice(message)
        if voice is not None:
            self.store.log_message(member.id, "in", "[voice note]", "voice", message.message_id)
            event = InboundEvent(
                "voice",
                member,
                message.chat.id,
                message.message_id,
                clock.now(),
                update_id,
                voice=voice,
            )
        elif (picture := await self._download_picture(message)) is not None:
            others = [m for m in album if m is not None]
            more = [p for m in others if (p := await self._download_picture(m)) is not None]
            # An album has one caption, on whichever picture it was typed with.
            caption = next((c for m in (message, *others) if (c := (m.caption or "").strip())), "")
            logged = f"{PICTURE_LOG} {caption}".strip()  # never the bytes
            self.store.log_message(member.id, "in", logged, "picture", message.message_id)
            for other in others:  # each counts towards the daily cap (F34g)
                self.store.log_message(member.id, "in", PICTURE_LOG, "picture", other.message_id)
            replied = next(
                (m.reply_to_message for m in (message, *others) if m.reply_to_message), None
            )
            event = InboundEvent(
                "picture",
                member,
                message.chat.id,
                message.message_id,
                clock.now(),
                update_id,
                text=caption,
                picture=picture,
                more_pictures=tuple(more),
                media_group=message.media_group_id or "",
                reply_to_message_id=replied.message_id if replied else None,
            )
        elif text:
            self.store.log_message(member.id, "in", text, "chat", message.message_id)
            event = InboundEvent(
                "text",
                member,
                message.chat.id,
                message.message_id,
                clock.now(),
                update_id,
                text=text,
                reply_to_message_id=(
                    message.reply_to_message.message_id if message.reply_to_message else None
                ),
            )
        else:
            return  # stickers and the like aren't handled
        await self._dispatch(event)

    async def _on_group_message(self, update_id: int, message: Message) -> None:
        """A group message: the link command, or a family member talking to Themi in the
        family group. Nothing else is handled or logged (never what anyone wrote)."""
        chat = message.chat
        if message.migrate_to_chat_id is not None:
            if self.family_group.moved(chat.id, message.migrate_to_chat_id):
                log.info("The family group became a supergroup; following it")
            return
        user = message.from_user
        member = self.store.member_by_telegram(user.id) if user is not None else None
        text = message.text or ""
        command = text.split(maxsplit=1)[0].lower() if text.strip() else ""
        if command.split("@")[0] == LINK_COMMAND and self._for_this_bot(command):
            if member is not None:
                await self._link_group(member, chat.id, chat.title or "", text)
            return
        if not self.family_group.is_family(chat.id):
            log.info("Ignoring a message in an unlinked group (chat %s)", chat.id)
            return
        if member is None:
            log.info("Ignoring a family group message from a non-member (%s)", user and user.id)
            return
        if message.left_chat_member is not None:  # HH10: asked in their own chat from now on
            gone = self.store.member_by_telegram(message.left_chat_member.id)
            if gone is not None:
                self.family_group.left(gone.id)
            return
        self.family_group.joined(member.id)
        if not self._addressed_to_me(message, text):
            # the family talking among themselves; who, never the words
            log.debug("A family group message from member %s, not meant for Themi", member.id)
            return
        text = self._without_mention(text)
        voice = await self._download_voice(message)
        if voice is not None:
            self.store.log_message(
                member.id, "in", "[voice note, group]", "voice", message.message_id
            )
            event = InboundEvent(
                "voice",
                member,
                chat.id,
                message.message_id,
                clock.now(),
                update_id,
                voice=voice,
                in_group=True,
            )
        elif text:
            self.store.log_message(member.id, "in", text, "group", message.message_id)
            event = InboundEvent(
                "text",
                member,
                chat.id,
                message.message_id,
                clock.now(),
                update_id,
                text=text,
                reply_to_message_id=(
                    message.reply_to_message.message_id if message.reply_to_message else None
                ),
                in_group=True,
            )
        else:
            return
        await self._dispatch(event)

    async def _in_group(self, chat_id: int) -> list[int]:
        """HH10: which members Telegram says are in this group."""
        found = []
        for member in self.store.list_members():
            if member.telegram_user_id is None:
                continue
            with suppress(TelegramError, RuntimeError):
                seen = await self.bot.get_chat_member(chat_id, member.telegram_user_id)
                if seen.status not in (ChatMember.LEFT, ChatMember.BANNED):
                    found.append(member.id)
        return found

    async def _link_group(self, member: Member, chat_id: int, title: str, text: str) -> None:
        argument = text.split(maxsplit=1)[1].strip().lower() if " " in text.strip() else ""
        if not member.is_admin:
            await self._send_raw(
                member, chat_id, at_home(self.store, GROUP_ADMIN_ONLY_TEXT), kind="system"
            )
            return
        if argument in ("off", "unlink", "stop"):
            linked = self.family_group.is_family(chat_id)
            if linked:
                self.family_group.unlink()
                log.info("Member %s unlinked the family group", member.id)
            words = GROUP_UNLINKED_TEXT if linked else GROUP_NOT_LINKED_TEXT
            await self._send_raw(member, chat_id, at_home(self.store, words), kind="system")
            return
        self.family_group.link(chat_id, title, member, await self._in_group(chat_id))
        you_all = together(self.store).you_all
        log.info("Member %s linked chat %s as the family group", member.id, chat_id)
        with suppress(TelegramError, RuntimeError):
            await self.bot.get_me()  # the privacy setting may have changed since start
        if self._reads_group_messages():
            words = GROUP_LINKED_TEXT.format(you_all=you_all)
        else:
            log.warning(PRIVACY_WARNING)
            words = GROUP_LINKED_PRIVACY_TEXT.format(you_all=you_all)
        await self._send_raw(member, chat_id, at_home(self.store, words), kind="system")

    @property
    def _username(self) -> str:
        try:
            return (self.bot.username or "").lower()
        except RuntimeError:  # not initialized (unit tests that skip start())
            return ""

    def _for_this_bot(self, command: str) -> bool:
        """`/familygroup@other_bot` is for another bot in the same group."""
        _, _, target = command.partition("@")
        return not target or target == self._username

    def _addressed_to_me(self, message: Message, text: str) -> bool:
        if text.startswith("/"):
            return self._for_this_bot(text.split(maxsplit=1)[0].lower())
        replied = message.reply_to_message
        if replied is not None and replied.from_user is not None and replied.from_user.is_bot:
            try:
                return replied.from_user.id == self.bot.id
            except RuntimeError:  # not initialized
                return False
        if NAME_FIRST.match(text):
            return True
        name = self._username
        return bool(name) and f"@{name}" in text.lower()

    def _without_mention(self, text: str) -> str:
        if text.startswith("/"):
            return text.strip()
        text = NAME_FIRST.sub("", text, count=1)
        name = self._username
        if not name:
            return text.strip()
        return re.sub(rf"@{re.escape(name)}\b[,:]?", "", text, flags=re.IGNORECASE).strip()

    async def _dispatch(self, event: InboundEvent) -> None:
        if self.handler is None:
            raise RuntimeError("TelegramChannel.handler must be set before polling")
        await self.handler.handle(event, self)

    async def _download_voice(self, message: Message) -> VoiceNote | None:
        media = message.voice or message.audio
        if media is None:
            return None
        if media.file_size and media.file_size > MAX_VOICE_BYTES:
            log.info("Skipping a %d-byte voice note (too large)", media.file_size)
            return None
        file = await self.bot.get_file(media.file_id)
        data = bytes(await file.download_as_bytearray())
        return VoiceNote(data, media.mime_type or "audio/ogg", int(_seconds(media.duration)))

    async def _download_picture(self, message: Message) -> Picture | None:
        """F34g: a photo (its largest size under the limit) or an image sent as a file,
        downloaded to memory only. F29hb: a PDF sent as a file comes the same way (a guide
        from a PDF), under the same limit."""
        if message.photo:
            sizes = [
                p for p in message.photo if not p.file_size or p.file_size <= MAX_PICTURE_BYTES
            ]
            if not sizes:
                log.info("Skipping a photo (every size is too large)")
                return None
            best = max(sizes, key=lambda p: p.width * p.height)
            file_id, mime_type = best.file_id, "image/jpeg"  # Telegram's photos are JPEGs
        elif message.document and picture_like(message.document.mime_type or ""):
            document = message.document
            if document.file_size and document.file_size > MAX_PICTURE_BYTES:
                log.info("Skipping a %d-byte image (too large)", document.file_size)
                return None
            file_id, mime_type = document.file_id, str(document.mime_type)
        else:
            return None
        file = await self.bot.get_file(file_id)
        data = bytes(await file.download_as_bytearray())
        if len(data) > MAX_PICTURE_BYTES:
            return None
        return Picture(data, mime_type)

    async def _pair(self, telegram_user_id: int, chat_id: int, code: str) -> None:
        existing = self.store.member_by_telegram(telegram_user_id)
        if existing is not None:
            await self._send_raw(existing, chat_id, ALREADY_PAIRED_TEXT, kind="system")
            return
        if self._pairing_blocked(telegram_user_id):
            log.info(
                "Ignoring pairing attempt from rate-limited Telegram user %s", telegram_user_id
            )
            return
        try:
            member = self.store.redeem_invite(code, telegram_user_id) if code else None
        except InviteError:
            member = None
        if member is None:
            self._pairing_failures.setdefault(telegram_user_id, []).append(clock.now())
            log.info("Failed pairing attempt from Telegram user %s", telegram_user_id)
            await self.bot.send_message(chat_id, BAD_CODE_TEXT)
            return
        log.info("Paired Telegram user %s with member %s", telegram_user_id, member.id)
        await self._send_raw(member, chat_id, PAIRED_TEXT.format(name=member.name), kind="system")

    def _pairing_blocked(self, telegram_user_id: int) -> bool:
        cutoff = clock.now() - PAIRING_WINDOW
        recent = [t for t in self._pairing_failures.get(telegram_user_id, []) if t > cutoff]
        self._pairing_failures[telegram_user_id] = recent
        return len(recent) >= PAIRING_FAILURE_LIMIT

    async def _on_button(self, update_id: int, query: CallbackQuery) -> None:
        member = self.store.member_by_telegram(query.from_user.id)
        if member is None:
            log.info("Ignoring a button tap from unknown Telegram user %s", query.from_user.id)
            await self._answer(query)
            return
        tap = claim(self.store.db, query.data or "", member)
        if not isinstance(tap, Tap):
            await self._answer(
                query, NOT_YOURS_TEXT if tap == "not yours" else ALREADY_HANDLED_TEXT
            )
            return
        await self._answer(query)
        message_id = query.message.message_id if query.message is not None else tap.message_id
        self.store.log_message(member.id, "in", f"[tapped: {tap.label}]", "button", message_id)
        press = ButtonPress(tap.label, tap.kind, tap.payload, message_id)
        chat_id = query.message.chat.id if query.message is not None else member.telegram_user_id
        if chat_id is not None and self.family_group.is_family(chat_id):
            self.family_group.joined(member.id)
        event = InboundEvent(
            "button",
            member,
            chat_id or 0,
            message_id,
            clock.now(),
            update_id,
            button=press,
            in_group=chat_id is not None and self.family_group.is_family(chat_id),
        )
        await self._dispatch(event)

    async def _answer(self, query: CallbackQuery, text: str | None = None) -> None:
        # Always answer, or the button keeps spinning on the person's phone.
        with suppress(TelegramError):
            await self.bot.answer_callback_query(query.id, text=text)

    async def _on_reaction(self, update_id: int, reaction: MessageReactionUpdated) -> None:
        if reaction.user is None or reaction.chat.type != ChatType.PRIVATE:
            return
        member = self.store.member_by_telegram(reaction.user.id)
        if member is None:
            return
        before = {_emoji(r) for r in reaction.old_reaction}
        after = {_emoji(r) for r in reaction.new_reaction}
        added = tuple(e for r in reaction.new_reaction if (e := _emoji(r)) and e not in before)
        removed = tuple(e for r in reaction.old_reaction if (e := _emoji(r)) and e not in after)
        if not added and not removed:
            return
        if added:
            self.store.log_message(
                member.id, "in", f"[reacted {' '.join(added)}]", "reaction", reaction.message_id
            )
        event = InboundEvent(
            "reaction",
            member,
            reaction.chat.id,
            reaction.message_id,
            clock.now(),
            update_id,
            reaction=Reaction(added, reaction.message_id, removed),
        )
        await self._dispatch(event)

    # ----- outbound -----------------------------------------------------------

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
        """Send a message (with buttons) to the member's own chat, or to `chat_id` (the
        family group) on their behalf. `anyone`: any family member may tap its buttons.
        Returns its message id."""
        return await self._send_raw(
            member,
            chat_id if chat_id is not None else _chat_id(member),
            text,
            buttons,
            kind=kind,
            link_preview=link_preview,
            anyone=anyone,
        )

    async def send_photo(
        self,
        member: Member,
        photo: bytes,
        caption: str = "",
        *,
        kind: str = "photo",
        buttons: Sequence[Button] = (),
    ) -> int:
        """A picture with a caption (and buttons, DC4), to the member's own chat (BD4b).
        Returns its id."""
        group_id, markup = self._keyboard(member, buttons)
        try:
            sent = await self._with_flood_retry(
                lambda: self.bot.send_photo(
                    _chat_id(member), photo, caption=caption or None, reply_markup=markup
                ),
                sends=True,
            )
        except MaybeSent:  # F49a: in the chat's history all the same, with no id
            self.store.log_message(member.id, "out", f"[picture] {caption}".strip(), kind)
            raise
        note_message(self.store.db, group_id, sent.message_id)
        self.store.log_message(member.id, "out", f"[picture] {caption}".strip(), kind,
                               sent.message_id)  # fmt: skip
        return sent.message_id

    def caption_limit(self, member: Member) -> int:
        """DC4: Telegram's longest caption."""
        return CAPTION_LIMIT

    async def edit_caption(
        self,
        member: Member,
        message_id: int,
        caption: str,
        buttons: Sequence[Button] = (),
        *,
        anyone: bool = False,
    ) -> None:
        """Replace a picture's caption and buttons (DC4: the morning message's picture)."""
        group_id, markup = self._keyboard(member, buttons, anyone=anyone)
        await self._with_flood_retry(
            lambda: self.bot.edit_message_caption(
                chat_id=_chat_id(member), message_id=message_id, caption=caption,
                reply_markup=markup,
            )
        )  # fmt: skip
        note_message(self.store.db, group_id, message_id)
        self.store.log_message(member.id, "out", f"[picture] {caption}", "edit", message_id)

    async def send_document(
        self, member: Member, data: bytes, filename: str, caption: str = "", *,
        kind: str = "document",
    ) -> int:  # fmt: skip
        """A file they asked for (EX3: an expense sheet's CSV), to their own chat."""
        try:
            sent = await self._with_flood_retry(
                lambda: self.bot.send_document(
                    _chat_id(member), data, filename=filename, caption=caption or None
                ),
                sends=True,
            )
        except MaybeSent:  # F49a
            self.store.log_message(member.id, "out", f"[file {filename}] {caption}".strip(), kind)
            raise
        self.store.log_message(member.id, "out", f"[file {filename}] {caption}".strip(), kind,
                               sent.message_id)  # fmt: skip
        return sent.message_id

    async def publish_commands(self, commands: Sequence[tuple[str, str]]) -> None:
        """Show the commands in Telegram's menu: (name without slash, description)."""
        await self.bot.set_my_commands([BotCommand(name, words) for name, words in commands])

    async def _send_raw(
        self,
        member: Member,
        chat_id: int,
        text: str,
        buttons: Sequence[Button] = (),
        *,
        kind: str = "chat",
        link_preview: bool = True,
        anyone: bool = False,
    ) -> int:
        group_id, markup = self._keyboard(member, buttons, anyone=anyone)
        preview = None if link_preview else LinkPreviewOptions(is_disabled=True)
        try:
            sent = await self._with_flood_retry(
                lambda: self.bot.send_message(
                    chat_id,
                    text,
                    reply_markup=markup,
                    link_preview_options=preview,
                    disable_notification=True if kinds.is_silent(kind) else None,
                ),
                sends=True,
            )
        except MaybeSent:  # F49a: in the chat's history all the same, with no id
            self.store.log_message(member.id, "out", text, kind)
            raise
        note_message(self.store.db, group_id, sent.message_id)
        self.store.log_message(member.id, "out", text, kind, sent.message_id)
        return sent.message_id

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
        """Replace a message's text (and buttons; none given removes them), in the member's
        own chat or in `chat_id` (the family group)."""
        group_id, markup = self._keyboard(member, buttons, anyone=anyone)
        chat = chat_id if chat_id is not None else _chat_id(member)
        await self._with_flood_retry(
            lambda: self.bot.edit_message_text(
                text, chat_id=chat, message_id=message_id, reply_markup=markup
            )
        )
        note_message(self.store.db, group_id, message_id)
        self.store.log_message(member.id, "out", text, "edit", message_id)

    async def react(self, member: Member, message_id: int, emoji: str) -> None:
        await self._with_flood_retry(
            lambda: self.bot.set_message_reaction(
                _chat_id(member), message_id, reaction=[ReactionTypeEmoji(emoji)]
            )
        )

    @asynccontextmanager
    async def typing(self, member: Member) -> AsyncIterator[None]:
        """Show "typing…" for as long as the block runs (in the family group while
        answering someone there)."""
        group = self.family_group.chat_id(TELEGRAM) if replies_to_group(member) else None
        chat_id = group if group is not None else _chat_id(member)

        async def show() -> None:
            with suppress(TelegramError):
                await self.bot.send_chat_action(chat_id, ChatAction.TYPING)

        async def keep_typing() -> None:
            while True:
                await asyncio.sleep(TYPING_REFRESH_SECONDS)
                await show()

        await show()  # right away, not after the first refresh interval
        task = asyncio.create_task(keep_typing())
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    def _keyboard(
        self, member: Member, buttons: Sequence[Button], *, anyone: bool = False
    ) -> tuple[str | None, InlineKeyboardMarkup | None]:
        if not buttons:
            return None, None
        group_id, tokens = store_tokens(self.store.db, member, buttons, anyone=anyone)
        made = []
        for button, token in zip(buttons, tokens, strict=True):
            if token is None and button.url is not None:  # F50c: a link, in their browser
                made.append(InlineKeyboardButton(button.label, url=button.url))
                continue
            if token is None:  # BD3a: a Mini App button opens the page; nothing comes back
                assert button.web_app is not None
                made.append(InlineKeyboardButton(button.label, web_app=WebAppInfo(button.web_app)))
                continue
            made.append(InlineKeyboardButton(button.label, callback_data=token))
        rows = [[made[i] for i in row] for row in button_rows([b.label for b in buttons])]
        return group_id, InlineKeyboardMarkup(rows)

    async def _with_flood_retry(self, call: Any, attempts: int = 3, *, sends: bool = False) -> Any:
        """`call`, tried again after flood control or a network error. `sends`: it sends a
        new message, so a read timeout (it went out; no answer came back) isn't tried again
        but raised as `MaybeSent` (F49a): Telegram has no way to ask whether it arrived."""
        for attempt in range(attempts):
            try:
                return await call()
            except RetryAfter as exc:
                if attempt == attempts - 1:
                    raise
                await self._sleep(_seconds(exc))
            except NetworkError as exc:
                if sends and maybe_sent(exc):
                    raise MaybeSent(str(exc) or type(exc).__name__) from exc
                if attempt == attempts - 1:
                    if isinstance(exc, BadRequest):
                        raise  # Telegram said no: a refusal, not the network
                    raise Unreachable(str(exc) or type(exc).__name__) from exc
                await self._sleep(self._rng.uniform(0, 2.0**attempt))
        raise AssertionError("unreachable")  # pragma: no cover


def maybe_sent(exc: BaseException) -> bool:
    """A timeout reading Telegram's answer: the request went out whole, so the message most
    likely arrived (F49a). A connect, pool or write timeout never got there."""
    return isinstance(exc, TimedOut) and isinstance(exc.__cause__, httpx.ReadTimeout)


def _chat_id(member: Member) -> int:
    if member.telegram_user_id is None:
        raise ValueError(f"{member.name} hasn't paired with Telegram yet")
    return member.telegram_user_id  # private chat id == user id


def _emoji(reaction: Any) -> str:
    return getattr(reaction, "emoji", "") or ""


def _seconds(value: Any) -> float:
    """PTB time periods are ints or timedeltas depending on version and settings."""
    if isinstance(value, RetryAfter):
        value = getattr(value, "_retry_after", None) or value.retry_after
    if isinstance(value, timedelta):
        return value.total_seconds()
    return float(value or 0)


def _albums(updates: Sequence[Update]) -> list[list[Update]]:
    """F34mb: updates in order, an album's pictures (the same `media_group_id` in one private
    chat, one after another) grouped together; every other update alone."""
    groups: list[list[Update]] = []
    for update in updates:
        message = update.message
        album = message.media_group_id if message is not None else None
        if album and groups:
            last = groups[-1][-1].message
            if (
                last is not None
                and last.media_group_id == album
                and last.chat.id == message.chat.id  # type: ignore[union-attr]
                and last.chat.type == ChatType.PRIVATE
            ):
                groups[-1].append(update)
                continue
        groups.append([update])
    return groups
