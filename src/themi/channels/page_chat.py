"""A chat with Themi on one of its own pages, as a channel: the website's (`/chat`) and the
wall's Talk sheet (CH3). Themi keeps the conversation itself, in a table its module makes;
the page draws it and brings what the person types, says and taps.

The module's table has the columns `web_chat_messages` has, and its files' table those of
`web_chat_files`. Pictures and files Themi sends are kept for FILES_KEPT and served only to
the person they're for; pictures people send are never kept (as on Telegram).
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from themi import clock
from themi.accounts import AccountStore, Member
from themi.channels.buttons import Tap, claim, note_message, store_tokens
from themi.channels.events import (
    MAX_PICTURE_BYTES,
    Button,
    ButtonPress,
    InboundEvent,
    InboundHandler,
    Picture,
    Reaction,
    VoiceNote,
    picture_like,
)
from themi.localtime import to_utc_iso

log = logging.getLogger(__name__)

SHOWN = 60  # a page shows the latest messages
SEARCHED = 2000  # a search looks this far back
QUOTE = 80  # characters of the message a reply quotes
REACTIONS = ("👍", "👎", "✅", "💤")  # under Themi's messages: liked, wrong, approve, snooze
CAPTION = 4000  # a page's caption is as long as a message
PICTURE_LOG = "[a picture]"
VOICE_LOG = "[voice note]"
UNHEARD = "(couldn't make that out)"
FILES_KEPT = timedelta(days=30)
ALBUM = 10  # pictures in one message, as Telegram's
TOO_BIG = "That picture was too big to send. One under 5 MB works."
NOT_A_PICTURE = "That file isn't a picture or a PDF, so it wasn't sent."
PNG, JPEG = "image/png", "image/jpeg"


@dataclass(frozen=True)
class ChatFile:
    id: int
    name: str
    mime_type: str

    @property
    def is_picture(self) -> bool:
        return self.mime_type.startswith("image/")


@dataclass(frozen=True)
class ChatMessage:
    id: int
    direction: str  # "in": theirs; "out": Themi's
    text: str
    buttons: tuple[str, ...]  # labels; a tap sends the button's index
    created_at: str
    edited: bool = False
    reactions: tuple[str, ...] = ()  # on Themi's: theirs; on theirs: Themi's
    quote: str = ""  # the start of the message this one replies to
    links: tuple[str | None, ...] = ()  # F50c: by button, where a link button goes
    kind: str = "chat"
    log_id: int | None = None  # its line in the message log
    files: tuple[ChatFile, ...] = ()
    button_kinds: tuple[str, ...] = ()  # by button, whose handler a tap goes to


class PageChat:
    reach = 1  # after a phone's surfaces when Themi starts a conversation (CH2)
    from_page = False  # what's said here is said on a page (InboundEvent.from_page)
    typed_kind = "chat"  # what the message log calls a typed line

    def __init__(
        self, store: AccountStore, name: str, table: str, files: str, first_number: int
    ) -> None:
        self.store = store
        self.db = store.db
        self.name = name
        self.table = table
        self.files = files
        self.first_number = first_number
        self.handler: InboundHandler | None = None
        self.last_poll_at: datetime | None = None  # nothing to poll: the page brings messages
        self.commands: list[tuple[str, str]] = []  # what "/" lists
        # CH2: told which messages have now been seen (member id, their numbers)
        self.seen_listeners: list[Callable[[int, list[int]], None]] = []
        # AP8b: told of each new message of Themi's (whose, its number, its words)
        self.sent_listeners: list[Callable[[Member, int, str], None]] = []
        self._typing: dict[int, int] = {}  # member id -> typing blocks running for them
        self._answering: set[asyncio.Task[None]] = set()  # answers the page didn't wait for
        self._busy: dict[int, int] = {}  # member id -> how many of those
        self._turns: dict[int, asyncio.Lock] = {}
        self._failed: set[int] = set()  # members whose last message couldn't be answered

    # ----- the channel ----------------------------------------------------------------

    async def start(self) -> None:
        pass

    async def stop(self) -> None:
        await self.settle()

    async def run(self, stop: asyncio.Event | None = None) -> None:
        if stop is not None:
            await stop.wait()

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
        message_id = self._keep_out(member, text, text, buttons, kind, anyone=anyone)
        self._tell(member, message_id, text)
        return message_id

    def _tell(self, member: Member, message_id: int, text: str) -> None:
        for listener in self.sent_listeners:
            listener(member, message_id, text)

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
        self._change(member, message_id, text, buttons, anyone)

    def _change(
        self,
        member: Member,
        message_id: int,
        text: str,
        buttons: Sequence[Button],
        anyone: bool,
    ) -> None:
        """New words and buttons on a message of Themi's: its text, or its picture's caption."""
        if self._row(member, message_id, "out") is None:
            raise LookupError(f"no message {message_id} on {self.name}")
        self.db.execute(
            f"UPDATE {self.table} SET text = ?, buttons = ?, edited_at = ? "
            "WHERE id = ? AND member_id = ?",
            (text, self._buttons(member, message_id, buttons, anyone), to_utc_iso(clock.now()),
             message_id, member.id),
        )  # fmt: skip
        self.store.log_message(member.id, "out", text, "edit", message_id)

    async def send_photo(
        self,
        member: Member,
        photo: bytes,
        caption: str = "",
        *,
        kind: str = "photo",
        buttons: Sequence[Button] = (),
    ) -> int:
        logged = f"[picture] {caption}".strip()
        message_id = self._keep_out(member, caption, logged, buttons, kind)
        png = photo[:8] == b"\x89PNG\r\n\x1a\n"
        self._keep_file(member, message_id, photo, "picture.png" if png else "picture.jpg",
                        PNG if png else JPEG)  # fmt: skip
        self._tell(member, message_id, caption or "A picture")
        return message_id

    def caption_limit(self, member: Member) -> int:
        return CAPTION

    async def edit_caption(
        self,
        member: Member,
        message_id: int,
        caption: str,
        buttons: Sequence[Button] = (),
        *,
        anyone: bool = False,
    ) -> None:
        self._change(member, message_id, caption, buttons, anyone)

    async def send_document(
        self, member: Member, data: bytes, filename: str, caption: str = "", *,
        kind: str = "document",
    ) -> int:  # fmt: skip
        logged = f"[file {filename}] {caption}".strip()
        message_id = self._keep_out(member, caption or filename, logged, (), kind)
        self._keep_file(member, message_id, data, filename, "application/octet-stream")
        self._tell(member, message_id, caption or filename)
        return message_id

    @asynccontextmanager
    async def typing(self, member: Member) -> AsyncIterator[None]:
        self._typing[member.id] = self._typing.get(member.id, 0) + 1
        try:
            yield
        finally:
            left = self._typing[member.id] - 1
            if left:
                self._typing[member.id] = left
            else:
                del self._typing[member.id]

    async def react(self, member: Member, message_id: int, emoji: str) -> None:
        """Themi's reaction on one of their messages (👀 while it reads, ✍ and the like)."""
        self.db.execute(
            f"UPDATE {self.table} SET reactions = ? WHERE id = ? AND member_id = ? "
            "AND direction = 'in'",
            (json.dumps([emoji] if emoji else []), message_id, member.id),
        )

    async def publish_commands(self, commands: Sequence[tuple[str, str]]) -> None:
        self.commands = list(commands)

    def heard(self, member: Member, message_id: int | None, text: str | None) -> None:
        """What a clip said, once it's transcribed: shown as their message."""
        log_id = self.db.scalar(  # its words' own line in the log, not "[voice note]"
            "SELECT MAX(id) FROM message_log WHERE member_id = ? AND telegram_message_id = ?",
            (member.id, message_id),
        )
        self.db.execute(
            f"UPDATE {self.table} SET text = ?, log_id = COALESCE(?, log_id) "
            "WHERE id = ? AND member_id = ? AND direction = 'in'",
            (text or UNHEARD, log_id, message_id, member.id),
        )

    # ----- the page's side ------------------------------------------------------------

    def join(self, member: Member) -> Member:
        """Put them on this surface, so Themi can write to them here."""
        if self.store.identity(member.id, self.name) is None:
            self.store.set_identity(member.id, self.name, str(member.id))
        return self.store.get_member(member.id)

    def is_typing(self, member: Member) -> bool:
        return member.id in self._typing

    def busy(self, member_id: int) -> bool:
        """Still working out an answer for them."""
        return self._busy.get(member_id, 0) > 0

    def failed(self, member_id: int) -> bool:
        """What they last said couldn't be answered: the page says so."""
        return member_id in self._failed

    async def receive(
        self,
        member: Member,
        text: str,
        reply_to: int | None = None,
        *,
        wait: bool = True,
        pictures: Sequence[Picture] = (),
    ) -> None:
        """What they wrote, with any pictures. `wait=False` keeps it and lets the agent answer
        in the background (the page shows the answer when it comes); a reply to a message
        not theirs is taken as a plain message."""
        member = self.join(member)
        if reply_to is not None and self._row(member, reply_to) is None:
            reply_to = None
        if pictures:
            shown = f"{PICTURE_LOG} {text}".strip()  # never the bytes
            message_id = self._keep_in(member, shown, "picture", reply_to)
            for _ in pictures[1:]:  # each counts towards the daily cap (F34g)
                self.store.log_message(member.id, "in", PICTURE_LOG, "picture", message_id)
            event = InboundEvent(
                "picture", member, member.id, message_id, clock.now(), 0, text=text,
                picture=pictures[0], more_pictures=tuple(pictures[1:]),
                media_group=str(message_id) if len(pictures) > 1 else "",
                reply_to_message_id=reply_to, from_page=self.from_page,
            )  # fmt: skip
        else:
            message_id = self._keep_in(member, text, self.typed_kind, reply_to)
            event = InboundEvent(
                "text", member, member.id, message_id, clock.now(), 0, text=text,
                reply_to_message_id=reply_to, from_page=self.from_page,
            )  # fmt: skip
        await self._answer(event, wait)

    async def hear(
        self, member: Member, voice: VoiceNote, reply_to: int | None = None, *, wait: bool = True
    ) -> int:
        """A clip from the page's mic: the agent transcribes it. Its message's number."""
        member = self.join(member)
        if reply_to is not None and self._row(member, reply_to) is None:
            reply_to = None
        message_id = self._keep_in(member, VOICE_LOG, "voice", reply_to)
        event = InboundEvent("voice", member, member.id, message_id, clock.now(), 0, voice=voice,
                             reply_to_message_id=reply_to, from_page=self.from_page)  # fmt: skip
        await self._answer(event, wait)
        return message_id

    async def react_as(self, member: Member, message_id: int, emoji: str) -> bool:
        """Their reaction on one of Themi's messages. One at a time, as on Telegram: the same
        emoji again takes it off. Adding one goes to the agent as a `reaction` event. False
        when there's no such message of Themi's to them, or no such reaction."""
        row = self._row(member, message_id, "out")
        if row is None or emoji not in REACTIONS:
            return False
        now = [] if json.loads(row["reactions"]) == [emoji] else [emoji]
        self.db.execute(
            f"UPDATE {self.table} SET reactions = ? WHERE id = ?", (json.dumps(now), message_id)
        )
        if now:
            member = self.join(member)
            self.store.log_message(member.id, "in", f"[reacted {emoji}]", "reaction", message_id)
            event = InboundEvent("reaction", member, member.id, message_id, clock.now(), 0,
                                 reaction=Reaction(tuple(now), message_id),
                                 from_page=self.from_page)  # fmt: skip
            await self._answer(event, wait=True)
        return True

    async def press(
        self, member: Member, message_id: int, index: int, *, wait: bool = True
    ) -> bool:
        """A tap on one of Themi's buttons. False when there's no such button of theirs, or
        it's been answered (here, or on another surface)."""
        row = self._row(member, message_id, "out")
        buttons = json.loads(row["buttons"]) if row is not None else []
        if not 0 <= index < len(buttons):
            return False
        b = buttons[index]
        if b.get("url"):  # F50c: a link opens in the browser; nothing to answer
            return False
        if b.get("token") and not isinstance(claim(self.db, b["token"], member), Tap):
            return False
        press = ButtonPress(b["label"], b["kind"], b["payload"], message_id)
        member = self.join(member)
        self.store.log_message(member.id, "in", f"[tapped: {b['label']}]", "button", message_id)
        event = InboundEvent("button", member, member.id, message_id, clock.now(), 0,
                             button=press, from_page=self.from_page)  # fmt: skip
        await self._answer(event, wait)
        return True

    def messages(
        self, member: Member, limit: int = SHOWN, since: datetime | None = None
    ) -> list[ChatMessage]:
        rows = self.db.query(
            f"SELECT m.*, r.text AS quoted, l.kind AS logged_kind FROM {self.table} m "
            f"LEFT JOIN {self.table} r ON r.id = m.reply_to "
            "LEFT JOIN message_log l ON l.id = m.log_id "
            "WHERE m.member_id = ? AND m.created_at >= ? ORDER BY m.id DESC LIMIT ?",
            (member.id, to_utc_iso(since) if since else "", limit),
        )
        files: dict[int, list[ChatFile]] = {}
        if rows:
            for f in self.db.query(
                f"SELECT id, message_id, name, mime_type FROM {self.files} "
                "WHERE member_id = ? AND message_id >= ? ORDER BY id",
                (member.id, rows[-1]["id"]),
            ):
                files.setdefault(f["message_id"], []).append(
                    ChatFile(f["id"], f["name"], f["mime_type"])
                )
        found = []
        for r in reversed(rows):
            buttons = json.loads(r["buttons"])
            found.append(
                ChatMessage(
                    r["id"],
                    r["direction"],
                    r["text"],
                    tuple(b["label"] for b in buttons),
                    r["created_at"],
                    edited=r["edited_at"] is not None,
                    reactions=tuple(json.loads(r["reactions"])),
                    quote=_quote(r["quoted"]),
                    links=tuple(b.get("url") for b in buttons),
                    kind=r["logged_kind"] or r["kind"],
                    log_id=r["log_id"],
                    files=tuple(files.get(r["id"], ())),
                    button_kinds=tuple(b["kind"] for b in buttons),
                )
            )
        return found

    def search(self, member: Member, words: str, limit: int = 20) -> list[ChatMessage]:
        """WS6: their messages and Themi's that have these words in them, newest first."""
        words = " ".join(words.split())[:80]
        if not words:
            return []
        like = "%" + words.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        rows = self.db.query(
            f"SELECT id FROM {self.table} WHERE member_id = ? AND text LIKE ? ESCAPE '\\' "
            "ORDER BY id DESC LIMIT ?",
            (member.id, like, limit),
        )
        found = {r["id"] for r in rows}
        every = self.messages(member, limit=SEARCHED)
        return [m for m in reversed(every) if m.id in found]

    def message(self, member: Member, message_id: int) -> ChatMessage | None:
        """One of Themi's messages to them, while it's among the latest."""
        latest = self.messages(member)
        return next((m for m in latest if m.id == message_id and m.direction == "out"), None)

    def quote(self, member: Member, message_id: int | None) -> str:
        """The start of one of their conversation's messages ("" if it isn't one)."""
        row = self._row(member, message_id) if message_id is not None else None
        return _quote(row["text"]) if row is not None else ""

    def file(self, member: Member, file_id: int) -> tuple[ChatFile, bytes] | None:
        """A picture or file Themi sent them; None for anyone else's."""
        row = self.db.one(
            f"SELECT * FROM {self.files} WHERE id = ? AND member_id = ?", (file_id, member.id)
        )
        if row is None:
            return None
        return ChatFile(row["id"], row["name"], row["mime_type"]), row["data"]

    # ----- seen (CH2) -----------------------------------------------------------------

    def unseen(self, member_id: int) -> int:
        """How many of Themi's messages here they haven't seen yet."""
        return int(
            self.db.scalar(
                f"SELECT COUNT(*) FROM {self.table} WHERE member_id = ? AND direction = 'out' "
                "AND seen_at IS NULL",
                (member_id,),
            )
            or 0
        )

    def unseen_text(self, member_id: int, message_id: int) -> str | None:
        """A message's words while they haven't seen it; None once they have."""
        row = self.db.one(
            f"SELECT text FROM {self.table} WHERE id = ? AND member_id = ? AND seen_at IS NULL",
            (message_id, member_id),
        )
        return (row["text"] or "A picture") if row is not None else None

    def saw(self, member: Member) -> None:
        """The page has just shown them the conversation."""
        new = [
            r["id"]
            for r in self.db.query(
                f"SELECT id FROM {self.table} WHERE member_id = ? AND direction = 'out' "
                "AND seen_at IS NULL",
                (member.id,),
            )
        ]
        if not new:
            return
        self.db.execute(
            f"UPDATE {self.table} SET seen_at = ? WHERE member_id = ? AND direction = 'out' "
            "AND seen_at IS NULL AND id <= ?",
            (to_utc_iso(clock.now()), member.id, max(new)),
        )
        for listener in self.seen_listeners:
            listener(member.id, new)

    # ----- answering ------------------------------------------------------------------

    async def settle(self) -> None:
        """Wait for the answers still being worked out (tests; stopping)."""
        while self._answering:
            await asyncio.gather(*self._answering, return_exceptions=True)

    async def _answer(self, event: InboundEvent, wait: bool) -> None:
        if wait:
            await self._hand_on(event)
            return
        member_id = event.member.id
        self._busy[member_id] = self._busy.get(member_id, 0) + 1
        task = asyncio.create_task(self._hand_on(event))
        self._answering.add(task)

        def done(finished: asyncio.Task[None]) -> None:
            self._answering.discard(finished)
            self._busy[member_id] -= 1
            if not finished.cancelled() and finished.exception() is not None:
                log.error("An answer on %s failed", self.name, exc_info=finished.exception())

        task.add_done_callback(done)

    async def _hand_on(self, event: InboundEvent) -> None:
        """Each person's in turn, as two Telegram messages are."""
        member_id = event.member.id
        async with self._turns.setdefault(member_id, asyncio.Lock()):
            self._failed.discard(member_id)
            try:
                if self.handler is None:
                    raise RuntimeError(f"nothing answers on {self.name}")
                await self.handler.handle(event, self)
            except Exception:
                self._failed.add(member_id)
                raise

    # ----- keeping --------------------------------------------------------------------

    def _row(self, member: Member, message_id: int, direction: str | None = None) -> Any:
        row = self.db.one(
            f"SELECT * FROM {self.table} WHERE id = ? AND member_id = ?", (message_id, member.id)
        )
        if row is None or (direction is not None and row["direction"] != direction):
            return None
        return row

    def _keep_in(self, member: Member, text: str, kind: str, reply_to: int | None) -> int:
        number = self._number()
        log_id = self.store.log_message(member.id, "in", text, kind, number)
        return self._keep(number, member.id, "in", text, kind, log_id, reply_to)

    def _keep_out(
        self,
        member: Member,
        text: str,
        logged: str,
        buttons: Sequence[Button],
        kind: str,
        *,
        anyone: bool = False,
    ) -> int:
        number = self._number()
        log_id = self.store.log_message(member.id, "out", logged, kind, number)
        made = self._buttons(member, number, buttons, anyone)
        return self._keep(number, member.id, "out", text, kind, log_id, None, made)

    def _number(self) -> int:
        highest = self.db.scalar(f"SELECT MAX(id) FROM {self.table}") or 0
        return max(int(highest), self.first_number) + 1

    def _keep(
        self,
        number: int,
        member_id: int,
        direction: str,
        text: str,
        kind: str,
        log_id: int,
        reply_to: int | None,
        buttons: str = "[]",
    ) -> int:
        self.db.execute(
            f"INSERT INTO {self.table} (id, member_id, direction, text, buttons, created_at, "
            "reply_to, kind, log_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (number, member_id, direction, text, buttons, to_utc_iso(clock.now()), reply_to,
             kind, log_id),
        )  # fmt: skip
        return number

    def _keep_file(
        self, member: Member, message_id: int, data: bytes, name: str, mime_type: str
    ) -> None:
        now = clock.now()
        self.db.execute(
            f"DELETE FROM {self.files} WHERE created_at < ?", (to_utc_iso(now - FILES_KEPT),)
        )
        self.db.execute(
            f"INSERT INTO {self.files} (message_id, member_id, name, mime_type, data, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (message_id, member.id, name[:120], mime_type, data, to_utc_iso(now)),
        )

    def _buttons(
        self, member: Member, message_id: int, buttons: Sequence[Button], anyone: bool
    ) -> str:
        """The buttons as kept: each with its token (as Telegram's), so one set is answered
        once whichever surface answers it. A Mini App button is a link to its page (CH5)."""
        group_id, tokens = store_tokens(self.db, member, buttons, anyone=anyone)
        note_message(self.db, group_id, message_id)
        return json.dumps(
            [
                {"label": b.label, "kind": b.kind, "payload": b.payload}
                | ({"url": _link(b)} if b.link else {"token": token})
                for b, token in zip(buttons, tokens, strict=True)
            ]
        )


async def pictures_in(form: Any) -> tuple[list[Picture], str]:
    """CH5: the pictures sent with a message, under Telegram's limits, and what to say of any
    left out. Held in memory only."""
    found, notice = [], ""
    for upload in form.getlist("pictures")[:ALBUM]:
        if isinstance(upload, str) or not upload.filename:
            continue  # an empty file box
        mime_type = (upload.content_type or "").split(";")[0].strip().lower()
        if not picture_like(mime_type):
            notice = NOT_A_PICTURE
        elif len(data := await upload.read(MAX_PICTURE_BYTES + 1)) > MAX_PICTURE_BYTES:
            notice = TOO_BIG
        elif data:
            found.append(Picture(data, mime_type))
    return found, notice


def _link(button: Button) -> str:
    """Where a link button goes. A Mini App is one of the website's own pages, so it opens
    there, signed in as they are."""
    if not button.web_app:
        return button.url or ""
    page = urlsplit(button.web_app)
    return urlunsplit(("", "", page.path or "/", page.query, page.fragment))


def _quote(text: str | None) -> str:
    if not text:
        return ""
    line = " ".join(text.split())
    return line if len(line) <= QUOTE else line[: QUOTE - 1].rstrip() + "…"
