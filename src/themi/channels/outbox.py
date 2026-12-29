"""The only way anything is sent to a person.

Priorities:
- `reply`: answers to something the person just said. Sent now, not counted.
- `urgent`: sent now, even in quiet hours (a tenant emergency, a missing bill).
- `normal`, `low`: Themi starting a conversation. These wait out quiet hours
  and busy times,
  respect the member's daily limit, and ask the receptivity provider whether
  now is a good moment. `low` is for things that can wait for a strong window
  (the energy engine tells them apart from prompt 19).

A `deadline` means "by then at the latest": once it passes, the receptivity
provider and daily limit stop holding the message back, but quiet hours
still do. A leave heads-up (kind `travel`, F38b) isn't held by anything and isn't
counted. `expires` means "no use after then": a message still waiting at that
moment is dropped, never sent late (a day's summary, bug #57).

A kind with a bundler (task nudges) may go as one message when several are
waiting at once: the bundler sends it and takes back the ones it covers.

The morning tray (MM2): while a person's morning message is due and not yet sent, the
`tray` hook may hold a proactive `normal` or `low` message in a tray ("tasks", "email",
"other") instead of sending it. It stays queued, out of the flush, until `release` sends
it as a reply (a tap on the morning message: not counted) or `untray` puts it back in the
normal flow.

The family group (34b): a reply to something said in the group goes back to the group,
and `to_group=True` sends a question to the family there. A group question waits until
everyone in the family is free at once (quiet hours, busy times, their pauses, a good
window). Group messages are shielded with the stricter partner's settings.

Messages are stored as written and shielded (PDA) at the moment they go out.
A failed send stays queued and is retried with backoff, so a Telegram outage
loses nothing.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable, Collection, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Literal, Protocol

from themi import clock
from themi.accounts import AccountStore, Member
from themi.ai.router import current_reply
from themi.ai.types import CallKind
from themi.channels import kinds
from themi.channels.events import Button, MaybeSent, Unreachable
from themi.channels.family_group import FamilyGroup, replies_to_group, shared_reader
from themi.channels.messages import Messages
from themi.channels.pauses import PauseBook
from themi.channels.pda import PdaShield, Shielded
from themi.channels.surfaces import answering, answering_on, own_screen_only
from themi.localtime import (
    free_from,
    free_until,
    in_busy_time,
    in_quiet_hours,
    member_day,
    member_day_start,
    next_waking_start,
    to_utc_iso,
)

log = logging.getLogger(__name__)

RETRY_BACKOFF = (
    timedelta(minutes=1),
    timedelta(minutes=5),
    timedelta(minutes=15),
    timedelta(hours=1),
)
# Someone is waiting on a reply, so it's tried again within seconds, and for longer.
REPLY_RETRY_BACKOFF = (
    timedelta(seconds=15),
    timedelta(seconds=30),
    timedelta(minutes=1),
    timedelta(minutes=2),
    timedelta(minutes=5),
    timedelta(minutes=15),
    timedelta(hours=1),
)
MAX_ATTEMPTS = 5  # F49b: for refusals; a network failure waits for the network instead
MAX_REPLY_ATTEMPTS = 8
# F49b (bugs #227, #228): retries after a network failure never wait longer than this, and a
# message with an expiry (a leave heads-up) no longer than SOON. A heads-up waited an hour,
# while Telegram was back after half of that, and was dropped as too late.
NETWORK_BACKOFF_CAP = timedelta(minutes=15)
EXPIRING_BACKOFF_CAP = timedelta(minutes=2)
# last_error's ending for a failure to reach the channel at all (not a refusal).
UNREACHABLE = " (unreachable)"
# CH2: last_error's words for one to somebody on no surface, and how long it waits.
NOWHERE = "no surface"
NOWHERE_WAIT = timedelta(minutes=5)
NOWHERE_KEPT = timedelta(days=1)
DEDUPE_WINDOW = timedelta(hours=24)
# F49a: what a send that went out with no answer back is recorded with. It's counted as sent.
MAYBE_SENT_ERROR = "TimedOut (maybe sent)"
# F49a: what `send_photo`/`send_document` return for one that maybe went: not None, so the
# caller doesn't send the words again; no real Telegram message has it.
UNKNOWN_MESSAGE_ID = -1


class Priority(StrEnum):
    REPLY = "reply"
    URGENT = "urgent"
    NORMAL = "normal"
    LOW = "low"


PROACTIVE = (Priority.URGENT, Priority.NORMAL, Priority.LOW)
IMMEDIATE = (Priority.REPLY, Priority.URGENT)
# A message whose deadline is in quiet hours or a busy time goes this long before it starts.
BEFORE_QUIET = timedelta(minutes=30)
ON_ITS_WAY = timedelta(minutes=1)  # AR3: a gated kind waits for one being sent right now
PRAISE_KIND = "praise"  # a warm word for something done (F19b): goes when it's news
SERVER_KIND = "server"  # how an update or restart they asked for went (F23a, bug #130)
BODY_DOUBLE_KIND = "body_double"  # a session's own questions, at the times they set (BD1a)
# F50a (Michael, bug #231: a 10 am reminder held by his 9-5 busy time and lost): a reminder
# they set goes at the time they set, held by nothing, as the leave heads-up does.
REMINDER_KIND = "reminder"
TRAVEL_KIND = "travel"
# F67c (Michael's idea #301): the address after a leave heads-up, with its Maps button; it
# goes when the heads-up does, so it breaks through as the heads-up does.
TRAVEL_MAP_KIND = "travel_map"
_PRIORITY_ORDER = {Priority.REPLY: 0, Priority.URGENT: 1, Priority.NORMAL: 2, Priority.LOW: 3}


class Sender(Protocol):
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
    ) -> int: ...

    async def edit_text(
        self,
        member: Member,
        message_id: int,
        text: str,
        buttons: Sequence[Button] = (),
        *,
        chat_id: int | None = None,
        anyone: bool = False,
    ) -> None: ...


BlockSource = Callable[["Member", datetime, datetime], list[tuple[datetime, datetime]]]
# A feature's own hold on a kind of message: (member, when) -> hold until, or None.
Gate = Callable[["Member", datetime], datetime | None]
# A feature's order for its own kind of message when several are due at once (T1): a
# queued row -> a sort key, lower first.
Order = Callable[[dict[str, Any]], tuple[Any, ...]]
# Several queued rows of one kind, ready for one person at once: send them as one message
# (and take them back) if it suits, returning True; False leaves them as they are.
Bundler = Callable[["Member", list[dict[str, Any]]], Awaitable[bool]]
# A held message of one kind, about to go: its text as things stand now (with its buttons,
# if they change too), or None if there's nothing left to say (F19a, bug #99: a list written
# at 7:36 went at 9:15 as written).
Refresher = Callable[["Member", dict[str, Any]], str | tuple[str, Sequence[Button]] | None]
# DC4: a picture a message carries, drawn as it goes (after its refresher): the PNG, or None
# to send the words alone.
PictureMaker = Callable[["Member", dict[str, Any]], Awaitable[bytes | None]]
# F49g: the words to send with a picture once it's drawn, instead of the row's (None: the
# row's). A picture that couldn't be drawn always goes as the row's full words.
Caption = Callable[["Member", dict[str, Any]], "str | None"]


class ReceptivityProvider(Protocol):
    def not_before(
        self, member: Member, priority: Priority, now: datetime, kind: str = "chat"
    ) -> datetime:
        """The earliest good moment to reach `member` (return `now` when it's fine). `kind`:
        the message's, so one that tends to wait can wait for a better part of the day."""
        ...


class TrayHold(Protocol):
    def tray_for(self, member: Member, row: dict[str, Any], now: datetime) -> str | None:
        """The tray a proactive message waits in this morning, or None to send it as usual."""
        ...

    def morning_on(self, member: Member) -> bool:
        """Whether the person's mornings start with the morning message (MM3: the morning
        list's bundler stands down then)."""
        ...


class AlwaysReceptive:
    """Until the energy engine exists (prompt 19): any time outside quiet hours is fine."""

    def not_before(
        self, member: Member, priority: Priority, now: datetime, kind: str = "chat"
    ) -> datetime:
        return now


@dataclass(frozen=True)
class OutboxResult:
    # KM4: "refused": to a child, a kind that isn't child-safe or while she has no channel
    status: Literal["sent", "queued", "duplicate", "failed", "refused"]
    outbox_id: int | None
    message_id: int | None = None
    send_after: datetime | None = None


class Outbox(Messages):
    def __init__(
        self,
        store: AccountStore,
        sender: Sender,
        shield: PdaShield,
        receptivity: ReceptivityProvider | None = None,
        pauses: PauseBook | None = None,
    ) -> None:
        super().__init__(store.db)
        self.store = store
        self.sender = sender
        self.shield = shield
        self.receptivity = receptivity or AlwaysReceptive()
        self.pauses = pauses or PauseBook(store.db)
        # MG5: holds on an account (`Services.account_holds`): a reason refuses the message
        self.holds: list[Callable[[Member, str], str | None]] = []
        # KM4: the kinds that may reach a child member (a module's `child_safe_kinds`)
        self.child_safe: set[str] = set()
        # CH3: replies (`router.current_reply`) that aren't for a screen others can see
        self.own_screen_replies: set[int | None] = set()
        # Called after each successful delivery with (outbox row, telegram message id).
        self.sent_listeners: list[Callable[[dict[str, Any], int | None], None]] = []
        # The same, for listeners that send or edit messages themselves (F29c).
        self.after_sent: list[Callable[[dict[str, Any]], Awaitable[None]]] = []
        # Busy events from someone's calendar (S2), which hold messages like busy times:
        # (member, start, end) -> [(starts, ends)]. None without Google.
        self.calendar_blocks: BlockSource | None = None
        # EM8b, set by the app from the energy model: a hint for the shield's rewrite ("Keep
        # it short."), and when a kind someone chose to bundle may go.
        self.shape_hint: Callable[[Member], str] | None = None
        self.bundled: Callable[[Member, str, datetime], datetime | None] | None = None
        # Rows on their way out (id -> member, kind), so a flush running meanwhile doesn't
        # send them again, and a gated kind's next one waits for this one (AR3: a job can be
        # sending while the flush runs).
        self._sending: dict[int, tuple[int, str]] = {}
        # F49b: when a send last failed to reach the channel; a poll after it means it's back.
        self._unreachable_at: datetime | None = None
        # Holds a feature puts on its own kind ("task": one nudge at a time, idea #11).
        self.gates: dict[str, Gate] = {}
        # F61a (bug #266): kinds busy times and calendar events don't hold (the washer's
        # "into the dryer?" on a work day at home). Quiet hours and a pause still do.
        self.past_busy: set[str] = set()
        self.orders: dict[str, Order] = {}
        # Several of a kind waiting at once, sent as one (the morning list, bug #49).
        self.bundlers: dict[str, Bundler] = {}
        self.refreshers: dict[str, Refresher] = {}
        self.pictures: dict[str, PictureMaker] = {}  # DC4: by name ("day_card")
        self.captions: dict[str, Caption] = {}  # F49g: by the picture's name
        self.family_group = FamilyGroup(store.db)
        # MM2: holds the morning's proactive messages behind the morning message's buttons.
        self.tray: TrayHold | None = None

    @property
    def _tz(self) -> str:
        family = self.store.get_family()
        return family.timezone if family else "UTC"

    # ----- sending ------------------------------------------------------------

    def _refuse_child(self, member: Member, kind: str) -> str:
        """KM4: why a message can't go to this child ("" when it can). Nothing reaches a
        child by accident: only a child-safe kind, and only once she has a channel (KT)."""
        if kind not in self.child_safe:
            return "not a child-safe kind"
        if not member.reachable:
            return "the child has no channel"
        return ""

    async def send_about(
        self, child_id: int, text: str, *, priority: Priority, kind: str, **options: Any
    ) -> list[OutboxResult]:
        """KM4: something about a child, to each of her guardians, as any message to them
        (quiet hours, their limits and timing as usual). The way modules report on a child."""
        return [
            await self.send(adult, text, priority=priority, kind=kind, **options)
            for adult in self.store.guardians(child_id)
        ]

    async def send(
        self,
        member: Member,
        text: str,
        *,
        priority: Priority,
        buttons: Sequence[Button] = (),
        kind: str = "chat",
        dedupe_key: str | None = None,
        deadline: datetime | None = None,
        link_preview: bool = True,
        not_before: datetime | None = None,
        expires: datetime | None = None,
        to_group: bool = False,
        picture: str | None = None,
    ) -> OutboxResult:
        """`not_before` holds a proactive message until then at the earliest (replies and
        urgent messages never wait); after that, the usual timing rules apply.
        `picture`: a registered picture (`pictures`) drawn as it goes, sent with the words
        as its caption where the channel allows (DC4); the words alone if it can't be.
        `to_group`: a question for the family, sent to the family group (for `member`, who
        owns it) when everyone is free, with buttons anyone may tap. Without a group linked
        it fails."""
        if member.is_child and (refused := self._refuse_child(member, kind)):
            log.info("Refused a %s message to child member %s: %s", kind, member.id, refused)
            return OutboxResult("refused", None)
        for hold in self.holds:  # MG5
            if (held := hold(member, kind)) is not None:
                log.info("Held a %s message to member %s: %s", kind, member.id, held)
                return OutboxResult("refused", None)
        now = clock.now()
        priority = Priority(priority)
        chat_id = None
        if to_group or (priority in IMMEDIATE and replies_to_group(member)):
            chat_id = self._group_chat()
            # unlinked while they were talking: a reply goes to their own chat instead
            if chat_id is None and to_group:
                return OutboxResult("failed", None)
        if dedupe_key and self._is_duplicate(member.id, dedupe_key, now):
            return OutboxResult("duplicate", None)
        if to_group and chat_id is not None:
            start = max(now, not_before) if not_before and priority not in IMMEDIATE else now
            when = stored = self._earliest_together(member, priority, start, deadline, kind)
        else:
            when = self.send_time(
                member, priority, deadline=deadline, kind=kind, not_before=not_before, now=now
            )
            # A gate (one task nudge at a time) is checked again at every flush, not stored:
            # answering the nudge before it lets this one go at once.
            stored = self.send_time(
                member,
                priority,
                deadline=deadline,
                kind=kind,
                not_before=not_before,
                now=now,
                gated=False,
            )
        if expires is not None and stored >= expires:
            # F50a: it couldn't go before it stops being any use; say so, don't keep it
            log.warning(
                "Dropped message for member %s (%s): held by %s until %s, past its expiry",
                member.id, kind, self._hold_reason(member, priority, max(now, not_before or now),
                kind), stored.isoformat(),
            )  # fmt: skip
            return OutboxResult("failed", None)
        outbox_id = self.store.db.execute(
            "INSERT INTO outbox (member_id, text, buttons, priority, kind, dedupe_key, "
            "send_after, deadline, created_at, link_preview, expires_at, reply_id, chat_id, "
            "shared_buttons, picture, surface) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                member.id,
                text,
                json.dumps([_button_json(b) for b in buttons]),
                priority.value,
                kind,
                dedupe_key,
                to_utc_iso(stored),
                to_utc_iso(deadline) if deadline else None,
                to_utc_iso(now),
                int(link_preview),
                to_utc_iso(expires) if expires else None,
                current_reply.get(),  # P4: sent while a reply was being written
                chat_id,
                int(to_group),
                picture,
                # CH2: an answer goes back where it was asked, however late it goes
                answering_on(member.id) if priority is Priority.REPLY and not chat_id else None,
            ),
        )
        if when <= now and self._put_in_tray(self._row(outbox_id), now):
            return OutboxResult("queued", outbox_id)
        if when > now:
            log.info(
                "Queued %s message %s for member %s until %s",
                priority.value,
                outbox_id,
                member.id,
                when.isoformat(),
            )
            return OutboxResult("queued", outbox_id, send_after=when)
        return await self._deliver(self._row(outbox_id))

    def send_time(
        self,
        member: Member,
        priority: Priority,
        *,
        deadline: datetime | None = None,
        kind: str = "chat",
        not_before: datetime | None = None,
        now: datetime | None = None,
        gated: bool = True,
    ) -> datetime:
        """When a message queued now would go out, for wording that depends on the day."""
        now = now or clock.now()  # send() passes its own reading, so "now" is one moment
        priority = Priority(priority)
        start = now
        if not_before is not None and priority not in IMMEDIATE:
            start = max(now, not_before)
        return self._earliest(member, priority, start, deadline, kind, gated=gated)

    async def flush(self) -> int:
        """Send whatever is due. Returns how many went out. Run it from the scheduler."""
        now = clock.now()
        polled: datetime | None = getattr(self.sender, "last_poll_at", None)
        if polled is not None and (self._unreachable_at is None or polled > self._unreachable_at):
            self.back_online()  # F49b: the channel answered a poll since the last failure
        rows = self.store.db.query(
            "SELECT * FROM outbox WHERE status = 'queued' AND tray IS NULL AND send_after <= ?",
            (to_utc_iso(now),),
        )
        # MM2: first the morning's messages go in the tray, so a morning message going in
        # this same flush is built knowing what's behind its buttons.
        rows = [r for r in rows if not self._put_in_tray(r, now)]
        rows.sort(key=lambda r: (_PRIORITY_ORDER[Priority(r["priority"])], r["id"]))
        rows = self._in_their_order(rows)
        sent = 0
        ready: list[tuple[Member, dict[str, Any]]] = []
        for row in rows:
            if row["id"] in self._sending:
                continue
            if row["expires_at"] and datetime.fromisoformat(row["expires_at"]) <= now:
                self.store.db.execute("DELETE FROM outbox WHERE id = ?", (row["id"],))
                log.info("Dropped message %s: too late to be any use", row["id"])
                continue
            member = self.store.get_member(row["member_id"])
            deadline = datetime.fromisoformat(row["deadline"]) if row["deadline"] else None
            priority = Priority(row["priority"])
            if row["shared_buttons"] and row["chat_id"] is not None:
                when = self._earliest_together(member, priority, now, deadline, row["kind"])
            else:
                when = self._earliest(member, priority, now, deadline, row["kind"], gated=False)
            if when > now:
                if row["expires_at"] and datetime.fromisoformat(row["expires_at"]) <= when:
                    # F50a: held past the point it's any use; not a row that never goes
                    self.store.db.execute("DELETE FROM outbox WHERE id = ?", (row["id"],))
                    log.warning(
                        "Dropped message %s (%s): held by %s until %s, past its expiry",
                        row["id"], row["kind"], self._hold_reason(member, priority, now,
                        row["kind"]), when.isoformat(),
                    )  # fmt: skip
                    continue
                self.store.db.execute(
                    "UPDATE outbox SET send_after = ? WHERE id = ?", (to_utc_iso(when), row["id"])
                )
                continue
            if (fresh := self._refreshed(member, row)) is not None:
                ready.append((member, fresh))
        sent += await self._bundle(ready)
        for member, row in ready:
            if self._row_status(row["id"]) != "queued":
                continue  # went in a bundle
            if self._gated(member, row["kind"], now, Priority(row["priority"])):
                continue  # waits its turn; looked at again next flush
            if (await self._deliver(row)).status == "sent":
                sent += 1
        return sent

    # ----- the morning tray (MM2) ---------------------------------------------

    def _put_in_tray(self, row: dict[str, Any], now: datetime) -> bool:
        """Hold a proactive message for the morning message's buttons, if the tray takes
        it. Urgent messages, replies, answers and group questions never wait there."""
        if self.tray is None or row.get("tray") or row["chat_id"] is not None:
            return False
        if Priority(row["priority"]) not in (Priority.NORMAL, Priority.LOW):
            return False
        if kinds.timing(row["kind"]) != "held":
            return False
        member = self.store.get_member(row["member_id"])
        tray = self.tray.tray_for(member, row, now)
        if tray is None:
            return False
        self.store.db.execute("UPDATE outbox SET tray = ? WHERE id = ?", (tray, row["id"]))
        log.info("Held message %s for member %s in the %s tray", row["id"], member.id, tray)
        return True

    def trayed(self, member_id: int, tray: str | None = None) -> list[dict[str, Any]]:
        """What waits in a person's trays (or one tray), oldest first. Messages past their
        `expires` are dropped first, as the flush would."""
        self.store.db.execute(
            "DELETE FROM outbox WHERE member_id = ? AND status = 'queued' AND tray IS NOT NULL "
            "AND expires_at IS NOT NULL AND expires_at <= ?",
            (member_id, to_utc_iso(clock.now())),
        )
        if tray is None:
            return self.store.db.query(
                "SELECT * FROM outbox WHERE member_id = ? AND status = 'queued' "
                "AND tray IS NOT NULL ORDER BY id",
                (member_id,),
            )
        return self.store.db.query(
            "SELECT * FROM outbox WHERE member_id = ? AND status = 'queued' AND tray = ? "
            "ORDER BY id",
            (member_id, tray),
        )

    async def release(self, member: Member, tray: str) -> int:
        """Send what waits in a tray now, as replies to the tap that asked for it: no quiet
        hours, busy times or daily limit, and not counted. Each is brought up to date by its
        kind's refresher first. Returns how many went."""
        sent = 0
        rows = self.trayed(member.id, tray)
        rows = self._in_their_order(
            sorted(rows, key=lambda r: (_PRIORITY_ORDER[Priority(r["priority"])], r["id"]))
        )
        for row in rows:
            self.store.db.execute(
                "UPDATE outbox SET tray = NULL, priority = 'reply', send_after = ? WHERE id = ?",
                (to_utc_iso(clock.now()), row["id"]),
            )
            fresh = self._refreshed(member, {**row, "tray": None, "priority": "reply"})
            if fresh is not None and (await self._deliver(fresh)).status == "sent":
                sent += 1
        return sent

    def tray_waiting(self, member_id: int) -> int:
        """Put what's due to go to a person now in the tray, if it takes it: the morning
        message is about to be built. Returns how many went in."""
        now = clock.now()
        rows = self.store.db.query(
            "SELECT * FROM outbox WHERE member_id = ? AND status = 'queued' AND tray IS NULL "
            "AND send_after <= ?",
            (member_id, to_utc_iso(now)),
        )
        return sum(self._put_in_tray(row, now) for row in rows)

    def untray(self, member_id: int, tray: str | None = None) -> int:
        """Put held messages back in the normal flow (the morning message never went, or
        it was turned off). They keep their priority and are counted as usual."""
        rows = self.trayed(member_id, tray)
        for row in rows:
            self.store.db.execute(
                "UPDATE outbox SET tray = NULL, send_after = ? WHERE id = ?",
                (to_utc_iso(clock.now()), row["id"]),
            )
        return len(rows)

    def _refreshed(self, member: Member, row: dict[str, Any]) -> dict[str, Any] | None:
        """The row as its kind's refresher has it now, or None (taken back: nothing left)."""
        refresh = self.refreshers.get(row["kind"])
        if refresh is None:
            return row
        fresh = refresh(member, row)
        if fresh is None:
            self.store.db.execute("DELETE FROM outbox WHERE id = ?", (row["id"],))
            log.info("Dropped message %s: nothing left to say", row["id"])
            return None
        if isinstance(fresh, str):
            text, buttons = fresh, row["buttons"]
        else:
            text, buttons = fresh[0], json.dumps([_button_json(b) for b in fresh[1]])
        if (text, buttons) != (row["text"], row["buttons"]):
            self.store.db.execute(
                "UPDATE outbox SET text = ?, buttons = ? WHERE id = ?", (text, buttons, row["id"])
            )
        return {**row, "text": text, "buttons": buttons}

    async def _bundle(self, ready: list[tuple[Member, dict[str, Any]]]) -> int:
        """Offer each bundler the rows of its kind that are ready for one person, when
        there's more than one. Returns how many bundles went."""
        sent = 0
        for kind, bundler in self.bundlers.items():
            by_member: dict[int, list[dict[str, Any]]] = {}
            members: dict[int, Member] = {}
            for member, row in ready:
                if row["kind"] == kind:
                    by_member.setdefault(member.id, []).append(row)
                    members[member.id] = member
            for member_id, rows in by_member.items():
                if len(rows) > 1 and await bundler(members[member_id], rows):
                    sent += 1
        return sent

    def _row_status(self, outbox_id: int) -> str | None:
        return self.store.db.scalar("SELECT status FROM outbox WHERE id = ?", (outbox_id,))

    def _in_their_order(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Rows of a kind with its own order (task nudges: urgent and important first) are
        put in that order among the places they hold; everything else stays put."""
        for kind, order in self.orders.items():
            places = [i for i, r in enumerate(rows) if r["kind"] == kind]
            ordered = sorted(
                (rows[i] for i in places),
                key=lambda r: (_PRIORITY_ORDER[Priority(r["priority"])], order(r), r["id"]),
            )
            for i, row in zip(places, ordered, strict=True):
                rows[i] = row
        return rows

    async def send_photo(
        self, member: Member, photo: bytes, caption: str = "", *, kind: str = "photo"
    ) -> int | None:
        """A picture they asked for (BD4b), sent now as a reply. The caption is shielded
        like any message. None when the channel can't send pictures or it failed."""
        send = getattr(self.sender, "send_photo", None)
        if send is None or (member.is_child and self._refuse_child(member, kind)):
            return None
        try:
            shielded = await self.shield.apply(caption, member, kind=CallKind.INTERACTIVE)
            return await send(member, photo, shielded.text, kind=kind)
        except MaybeSent:  # F49a: it went out; the caller mustn't send the words as well
            log.warning("A picture for member %s may have gone; not sent again", member.id)
            return UNKNOWN_MESSAGE_ID
        except Exception:
            log.exception("A picture for member %s couldn't be sent", member.id)
            return None

    async def send_document(
        self, member: Member, data: bytes, filename: str, caption: str = "", *,
        kind: str = "document",
    ) -> int | None:  # fmt: skip
        """A file they asked for (EX3: an expense sheet as CSV), sent now as a reply. The
        caption is shielded like any message. None when the channel can't send files or it
        failed."""
        send = getattr(self.sender, "send_document", None)
        if send is None or (member.is_child and self._refuse_child(member, kind)):
            return None
        try:
            shielded = await self.shield.apply(caption, member, kind=CallKind.INTERACTIVE)
            return await send(member, data, filename, shielded.text, kind=kind)
        except MaybeSent:  # F49a
            log.warning("A file for member %s may have gone; not sent again", member.id)
            return UNKNOWN_MESSAGE_ID
        except Exception:
            log.exception("A file for member %s couldn't be sent", member.id)
            return None

    async def _deliver(self, row: dict[str, Any]) -> OutboxResult:
        if row["id"] in self._sending:
            return OutboxResult("queued", row["id"])
        self._sending[row["id"]] = (row["member_id"], row["kind"])
        try:
            if row["chat_id"] is None and self._nowhere(row):
                return self._wait_for_a_surface(row)
            return await self._deliver_now(row)
        finally:
            self._sending.pop(row["id"], None)

    def _surface_for(self, member: Member) -> str | None:
        """The surface a message to them goes to now (None: nowhere, or one channel alone)."""
        find: Any = getattr(self.sender, "surface_for", None)
        return find(member) if find is not None else None

    def _surface_of(self, member: Member, message_id: int) -> str | None:
        find: Any = getattr(self.sender, "surface_of", None)
        return find(member, message_id) if find is not None else None

    def _nowhere(self, row: dict[str, Any]) -> bool:
        """CH2: they're on no surface Themi has now (their chat was turned off, or they
        haven't paired yet)."""
        find: Any = getattr(self.sender, "surfaces", None)
        return find is not None and not find(self.store.get_member(row["member_id"]))

    def _wait_for_a_surface(self, row: dict[str, Any]) -> OutboxResult:
        """It waits, without using up its tries, for them to be on one; a day later it's
        given up on."""
        now = clock.now()
        if now - datetime.fromisoformat(row["created_at"]) >= NOWHERE_KEPT:
            log.warning("Giving up on outbox message %s: they're on no chat", row["id"])
            self.store.db.execute(
                "UPDATE outbox SET status = 'failed', last_error = ? WHERE id = ?",
                (NOWHERE, row["id"]),
            )
            return OutboxResult("failed", row["id"])
        again = now + NOWHERE_WAIT
        self.store.db.execute(
            "UPDATE outbox SET send_after = ?, last_error = ? WHERE id = ?",
            (to_utc_iso(again), NOWHERE, row["id"]),
        )
        return OutboxResult("queued", row["id"], send_after=again)

    def waiting_for_a_surface(self) -> int:
        """How many messages wait for someone to be on a surface (/health)."""
        return int(
            self.store.db.scalar(
                "SELECT COUNT(*) FROM outbox WHERE status = 'queued' AND last_error = ?",
                (NOWHERE,),
            )
            or 0
        )

    async def _deliver_now(self, row: dict[str, Any]) -> OutboxResult:
        member = self.store.get_member(row["member_id"])
        buttons = tuple(_button_from_json(b) for b in json.loads(row["buttons"]))
        priority = Priority(row["priority"])
        kind = CallKind.INTERACTIVE if priority in IMMEDIATE else CallKind.BACKGROUND
        chat_id = row["chat_id"]
        reader = self._group_reader(member) if chat_id is not None else member
        if chat_id is None and self.shape_hint is not None and (hint := self.shape_hint(member)):
            notes = f"{reader.phrasing_notes} {hint}".strip()  # EM8b: what works for them
            reader = replace(reader, phrasing_notes=notes)
        maybe = False
        # CH2: it goes where it's for: where they asked, or their own surface.
        token = answering.set((member.id, row["surface"]) if row["surface"] else None)
        surface = self._surface_for(member) if chat_id is None else None
        own = own_screen_only.set(row["reply_id"] in self.own_screen_replies)
        try:
            photo = await self._picture(member, row) if chat_id is None else None
            words = row["text"]
            if photo is not None and (caption := self.captions.get(row.get("picture") or "")):
                words = caption(member, row) or words  # F49g: what the picture doesn't show
            shielded = (
                Shielded(words, buttons)
                if kinds.as_written(row["kind"])
                else await self.shield.apply(words, reader, buttons=buttons, kind=kind)
            )
            message_id = None
            try:
                if photo is not None:
                    message_id = await self._send_picture(member, row, photo, shielded)
                as_caption = message_id is not None
                if message_id is None:
                    message_id = await self.sender.send_text(
                        member,
                        shielded.text,
                        shielded.buttons,
                        kind=row["kind"],
                        link_preview=bool(row["link_preview"]),
                        chat_id=chat_id,
                        anyone=bool(row["shared_buttons"]),
                    )
            except MaybeSent as exc:  # F49a: it went out; no answer came back
                log.warning(
                    "Outbox message %s may have gone (%s): counted as sent, not sent again",
                    row["id"],
                    exc,
                )
                maybe, message_id, as_caption = True, None, False
        except Exception as exc:
            return self._record_failure(row, exc)
        finally:
            answering.reset(token)
            own_screen_only.reset(own)
        if surface is not None and message_id is not None and not maybe:
            surface = self._surface_of(member, message_id) or surface  # the wall may pass it on
        self.store.db.execute(
            "UPDATE outbox SET status = 'sent', sent_at = ?, sent_text = ?, "
            "telegram_message_id = ?, picture_sent = ?, attempts = attempts + 1, "
            "last_error = ?, surface = ? WHERE id = ?",
            (
                to_utc_iso(clock.now()),
                shielded.text,
                message_id,
                int(as_caption),
                MAYBE_SENT_ERROR if maybe else None,
                surface,
                row["id"],
            ),
        )
        self.back_online()  # F49b: it got through, so may what was waiting on the network
        for listener in self.sent_listeners:
            try:
                listener(row, message_id)
            except Exception:
                log.exception("An outbox sent-listener failed for message %s", row["id"])
        for after in self.after_sent:
            try:
                await after(row)
            except Exception:
                log.exception("An outbox after-sent listener failed for message %s", row["id"])
        return OutboxResult("sent", row["id"], message_id)

    async def _picture(self, member: Member, row: dict[str, Any]) -> bytes | None:
        """The row's picture, drawn now; None when it has none, the channel shows no
        pictures, or it can't be drawn (the words go alone)."""
        draw = self.pictures.get(row.get("picture") or "")
        if draw is None or not callable(getattr(self.sender, "send_photo", None)):
            return None
        limit: Any = getattr(self.sender, "caption_limit", None)
        if limit is not None and limit(member) == 0:
            return None  # this person's channel shows no pictures (the website chat)
        # (caption_limit: the longest caption under a picture with buttons; None: pictures,
        # but words and buttons go as their own message; 0: no pictures at all.)
        try:
            return await draw(member, row)
        except Exception:
            log.exception("The %s picture for member %s couldn't be drawn", row["picture"],
                          member.id)  # fmt: skip
            return None

    async def _send_picture(
        self, member: Member, row: dict[str, Any], photo: bytes, shielded: Any
    ) -> int | None:
        """The picture with the words as its caption and the buttons under it, when the
        channel allows a caption that long: its message id. Otherwise the picture alone
        goes first, and None (the words follow as a message, with the buttons)."""
        limit: Any = getattr(self.sender, "caption_limit", None)
        room: int | None = None if limit is None else limit(member)
        send = self.sender.send_photo  # type: ignore[attr-defined]
        try:
            if room is not None and len(shielded.text) <= room:
                return await send(member, photo, shielded.text, kind=row["kind"],
                                  buttons=shielded.buttons)  # fmt: skip
            await send(member, photo, "", kind=row["kind"])
        except MaybeSent:
            if room is not None and len(shielded.text) <= room:
                raise  # F49a: the words went as its caption; the row counts as sent
            log.warning("A picture for member %s may have gone; the words follow", member.id)
        except Exception:
            log.exception("A picture for member %s couldn't be sent; the words go alone",
                          member.id)  # fmt: skip
        return None

    def _is_picture(self, member: Member, message_id: int) -> bool:
        return bool(
            self.store.db.one(
                "SELECT 1 FROM outbox WHERE member_id = ? AND telegram_message_id = ? "
                "AND picture_sent = 1",
                (member.id, message_id),
            )
        )

    async def edit(
        self,
        member: Member,
        message_id: int,
        text: str,
        buttons: Sequence[Button] = (),
        *,
        in_group: bool = False,
        anyone: bool = False,
    ) -> bool:
        """Change a message already sent (e.g. to show an approval's result).

        Edits are shielded like any message. A failed edit is logged and
        reported as False; it's never worth retrying. `in_group`: the message is in the
        family group (as is anything edited while answering someone there).
        """
        chat_id = None
        if in_group or replies_to_group(member):
            chat_id = self._group_chat()
            if chat_id is None and in_group:
                return False  # the message was in a group that's gone, or off
        reader = self._group_reader(member) if chat_id is not None else member
        try:
            shielded = await self.shield.apply(text, reader, buttons=buttons)
            if chat_id is None and self._is_picture(member, message_id):  # DC4
                await self.sender.edit_caption(  # type: ignore[attr-defined]
                    member, message_id, shielded.text, shielded.buttons, anyone=anyone
                )
                return True
            await self.sender.edit_text(
                member,
                message_id,
                shielded.text,
                shielded.buttons,
                chat_id=chat_id,
                anyone=anyone,
            )
        except Exception as exc:
            log.info("Couldn't edit message %s (%s)", message_id, type(exc).__name__)
            return False
        return True

    async def settle(
        self, about: str, text: str, *, since: datetime | None = None, but: int | None = None
    ) -> None:
        """Those about this already sent (`since`) stop asking: each now says `text`, without
        its buttons. `but`: the message whose button did it, which its caller edits."""
        for row in self.find(about=about, status="sent"):
            number = row["telegram_message_id"]
            if number is None or number == but:
                continue
            if since is None or row["sent_at"] >= to_utc_iso(since):
                await self.edit(self.store.get_member(row["member_id"]), number, text)

    async def react(self, member: Member, message_id: int, emoji: str) -> bool:
        """A reaction on one of their own messages (CM1b's ✍): a quiet acknowledgement, not
        a message, so it isn't shielded, held or counted. False if it couldn't be set."""
        react = getattr(self.sender, "react", None)
        if react is None:
            return False
        try:
            await react(member, message_id, emoji)
        except Exception as exc:
            log.info("Couldn't react to message %s (%s)", message_id, type(exc).__name__)
            return False
        return True

    def back_online(self) -> int:
        """F49b: the channel is reachable again, so every message waiting on a network
        failure is due now, and goes in the next flush in its usual order. How many."""
        now = to_utc_iso(clock.now())
        self._unreachable_at = None
        return self.store.db.update(
            "UPDATE outbox SET send_after = ? WHERE status = 'queued' AND last_error LIKE ? "
            "AND send_after > ?",
            (now, f"%{UNREACHABLE}", now),
        )

    def _record_failure(self, row: dict[str, Any], exc: Exception) -> OutboxResult:
        attempts = row["attempts"] + 1
        reply = Priority(row["priority"]) == Priority.REPLY
        backoff = REPLY_RETRY_BACKOFF if reply else RETRY_BACKOFF
        name = _error_name(exc)
        # F49b: a network failure isn't a refusal: it waits for the network, however long
        # (until it's back, or the message expires), rather than using up its tries.
        network = isinstance(exc, (ConnectionError, TimeoutError))
        if not network and attempts >= (MAX_REPLY_ATTEMPTS if reply else MAX_ATTEMPTS):
            log.error("Giving up on outbox message %s after %d attempts (%s)", row["id"],
                      attempts, name)  # fmt: skip
            self.store.db.execute(
                "UPDATE outbox SET status = 'failed', attempts = ?, last_error = ? WHERE id = ?",
                (attempts, name, row["id"]),
            )
            return OutboxResult("failed", row["id"])
        wait = backoff[min(attempts - 1, len(backoff) - 1)]
        if network:
            self._unreachable_at = clock.now()
            name += UNREACHABLE
            wait = min(wait, EXPIRING_BACKOFF_CAP if row["expires_at"] else NETWORK_BACKOFF_CAP)
        retry_at = clock.now() + wait
        log.warning(
            "Sending outbox message %s failed (%s); retrying at %s",
            row["id"],
            name,
            retry_at.isoformat(),
        )
        self.store.db.execute(
            "UPDATE outbox SET attempts = ?, last_error = ?, send_after = ? WHERE id = ?",
            (attempts, name, to_utc_iso(retry_at), row["id"]),
        )
        return OutboxResult("queued", row["id"], send_after=retry_at)

    # ----- timing -------------------------------------------------------------

    def _earliest(
        self,
        member: Member,
        priority: Priority,
        now: datetime,
        deadline: datetime | None,
        kind: str = "chat",
        *,
        gated: bool = True,
    ) -> datetime:
        if priority in IMMEDIATE or kinds.timing(kind) == "at_once":
            return now  # F38b: a leave heads-up held is a heads-up too late
        if kinds.timing(kind) == "answer":
            # A warm word answers what they just did (Michael, 2026-10-30), and an update's
            # result what they asked for (bug #130).
            return max(now, self.pauses.held_until(member, kind) or now)
        tz = self._tz
        overdue = deadline is not None and deadline <= now
        blocks = (
            self.calendar_blocks(member, now, now + timedelta(days=8))
            if self.calendar_blocks and kind not in self.past_busy
            else []
        )
        if kind in self.past_busy:
            member = replace(member, busy_times=())  # quiet hours still hold it
        when = free_from(member, now, tz, blocks)
        if not overdue and self.sent_today(member.id, now) >= member.daily_limit:
            when = max(when, next_waking_start(member, now, tz))
        if not overdue:
            when = max(when, self.receptivity.not_before(member, priority, when, kind))
            if deadline is not None and when > deadline:
                when = max(deadline, now)
        held = self.pauses.held_until(member, kind)  # the person asked: outranks a deadline
        if held is not None:
            when = max(when, held)
        if self.bundled is not None and not overdue and priority in (Priority.NORMAL, Priority.LOW):
            together = self.bundled(member, kind, when)  # EM8b: they chose once a day
            if together is not None:
                when = max(when, together)
        if gated:
            until = self._gate(member, kind, when)
            if until is not None:
                when = max(when, until)
        # Whatever was chosen, it can't land inside quiet hours or a busy time.
        when = free_from(member, when, tz, blocks)
        if deadline is not None and not overdue and held is None and when > deadline:
            # F20c: a deadline inside quiet hours ("tonight", due at 11 pm) goes before they
            # start, not the next morning, when it's past due.
            ends = free_until(member, deadline, tz, blocks)
            before = max(now, ends - BEFORE_QUIET)
            if before < ends and free_from(member, before, tz, blocks) == before:
                return before
        return when

    def _hold_reason(self, member: Member, priority: Priority, now: datetime, kind: str) -> str:
        """What's holding a message at `now`, in words for the log (F50a)."""
        tz = self._tz
        if self.pauses.held_until(member, kind) is not None:
            return "a pause"
        if in_quiet_hours(member, now, tz):
            return "quiet hours"
        if in_busy_time(member, now, tz):
            return "a busy time"
        if self.calendar_blocks and any(
            start <= now < end
            for start, end in self.calendar_blocks(member, now, now + timedelta(days=1))
        ):
            return "a calendar event"
        if self.sent_today(member.id, now) >= member.daily_limit:
            return "the daily limit"
        if self.receptivity.not_before(member, priority, now, kind) > now:
            return "the receptivity check"
        return "its gate"

    def group_members(self) -> list[Member]:
        """Everyone in the family group, as far as Themi knows (HH10)."""
        here = self.group_people()
        return [m for m in self.store.list_members() if m.id in here]

    def group_people(self) -> frozenset[int]:
        """Who can be reached in the group now: nobody when there's none, or it's off."""
        return self.family_group.people() if self._group_chat() is not None else frozenset()

    def group_is_off(self) -> bool:
        """IN20a: there's a linked group, on a channel this Themi doesn't have now."""
        return self.family_group.get() is not None and self._group_chat() is None

    def _group_chat(self) -> int | None:
        group = self.family_group.get()
        on: Any = getattr(self.sender, "channels", None)
        if group is None or (on is not None and group.channel not in on):
            return None
        return group.chat_id

    def _group_reader(self, owner: Member) -> Member:
        return shared_reader(owner, self.group_members())

    def _earliest_together(
        self,
        owner: Member,
        priority: Priority,
        now: datetime,
        deadline: datetime | None,
        kind: str,
    ) -> datetime:
        """The first moment that suits everyone in the group: each one's earliest from
        there, until they agree. A daily limit counts for each of them."""
        if priority in IMMEDIATE:
            return now
        members = self.group_members() or [owner]
        when = now
        for _ in range(12):  # each round only moves later; this settles in two or three
            latest = max(
                self._earliest(m, priority, when, deadline, kind, gated=False) for m in members
            )
            if latest == when:
                return when
            when = latest
        return when

    def _gated(self, member: Member, kind: str, now: datetime, priority: Priority) -> bool:
        if priority in IMMEDIATE or kinds.timing(kind) == "at_once":
            return False
        until = self._gate(member, kind, now)
        return until is not None and until > now

    def _gate(self, member: Member, kind: str, when: datetime) -> datetime | None:
        """A kind's own hold on its messages. One on its way out counts as out: its gate
        can't see it yet, and the next would go right behind it."""
        gate = self.gates.get(kind)
        if gate is None:
            return None
        if (member.id, kind) in self._sending.values():
            return when + ON_ITS_WAY
        return gate(member, when)

    def release_held(self, member: Member) -> int:
        """After a pause ends early, let held messages be reconsidered at the next flush."""
        return self.store.db.update(
            "UPDATE outbox SET send_after = ? WHERE member_id = ? AND status = 'queued' "
            "AND send_after > ? AND attempts = 0",
            (to_utc_iso(clock.now()), member.id, to_utc_iso(clock.now())),
        )

    def sent_today(
        self, member_id: int, now: datetime | None = None, *, but: Collection[str] = ()
    ) -> int:
        """Proactive messages already sent to the member since their day began (local
        midnight, or their rollover: F34j). A warm word for a tick on the wall (F19b) or an
        update's result (F23a) is an answer to what they did, and a leave heads-up (F38b)
        breaks through: neither counts, nor does any kind in `but`."""
        moment = now or clock.now()
        member = self.store.get_member(member_id)
        midnight = member_day_start(member, member_day(member, moment, self._tz), self._tz)
        uncounted = (*kinds.timed("answer", "at_once"), *but)
        return self.store.db.scalar(  # a question to the family group counts for everyone
            "SELECT COUNT(*) FROM outbox WHERE (member_id = ? OR shared_buttons = 1) "
            "AND status = 'sent' AND priority IN ('urgent', 'normal', 'low') "
            f"AND kind NOT IN ({', '.join('?' * len(uncounted))}) AND sent_at >= ?",
            (member_id, *uncounted, to_utc_iso(midnight)),
        )

    def _is_duplicate(self, member_id: int, key: str, now: datetime) -> bool:
        return bool(
            self.store.db.one(
                "SELECT 1 FROM outbox WHERE member_id = ? AND dedupe_key = ? AND "
                "(status = 'queued' OR (status = 'sent' AND sent_at >= ?))",
                (member_id, key, to_utc_iso(now - DEDUPE_WINDOW)),
            )
        )

    # ----- inspection ---------------------------------------------------------

    def _row(self, outbox_id: int) -> dict[str, Any]:
        row = self.store.db.one("SELECT * FROM outbox WHERE id = ?", (outbox_id,))
        assert row is not None
        return row

    def take_back(self, member: Member, kinds: set[str]) -> list[dict[str, Any]]:
        """VA2: withdraw a person's waiting messages of these kinds (a trip's held ones, at
        its end), each first brought up to date by its kind's refresher; those with nothing
        left to say are dropped there. Returns the rest, as they stood, oldest first."""
        taken = []
        for row in self.queued(member.id):
            if row["kind"] not in kinds or row["chat_id"] is not None:
                continue
            fresh = self._refreshed(member, row)
            if fresh is not None and self.cancel(row["id"]):
                taken.append(fresh)
        return sorted(taken, key=lambda r: r["id"])


def _error_name(exc: BaseException) -> str:
    """What a failure is called in the row: the channel's own error, behind `Unreachable`."""
    if isinstance(exc, Unreachable) and exc.__cause__ is not None:
        return type(exc.__cause__).__name__
    return type(exc).__name__


def _button_json(button: Button) -> dict[str, Any]:
    data = {"label": button.label, "kind": button.kind, "payload": button.payload}
    if button.web_app is not None:  # BD3a
        data["web_app"] = button.web_app
    if button.url is not None:  # F50c
        data["url"] = button.url
    return data


def _button_from_json(data: dict[str, Any]) -> Button:
    return Button(
        data["label"], data["kind"], data.get("payload") or {}, data.get("web_app"),
        data.get("url"),
    )  # fmt: skip
