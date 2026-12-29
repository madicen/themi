"""The mail hub (IN3a): reads every linked mail account, whichever service it's at, and is the
one place the features ask about mail.

- First run: the inbox's recent mail, as far back as the service goes. After that, what
  changed since the place it left off. The stored place moves only once everything has been
  read, so an interrupted sync resumes from where it last finished; mail already stored is
  never announced twice.
- A place the service no longer has means a fresh first run.
- Every account is polled on its own: an error, rate limit or dead sign-in for one never
  holds up the others. Errors back off; how long a service says to wait is honoured.
- A sign-in that's no longer accepted disables the account and tells its owner, once, through
  the outbox. Linking it again clears that.

Each new message is stored in `emails` and passed to every `listeners` callback as an
`EmailReceived`. Mail the person archived, read or deleted in their own app (idea #83) has its
row brought up to date and goes to every `handled_listeners` callback as (account, email id,
how).

One message can reach two of a person's accounts (IN3b). The second is stored with `copy_of`
set and goes to no listener, so it isn't sorted, announced or counted twice. What Themi does
to an email it does to its copies; a reply goes from the first one's account.

Nothing outside `themi.mail` and the services reads a message's id at its service or its
labels (`tools/check_mail.py`): the features name an email by its row, and ask here for a link
or a fact about it.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import make_msgid
from typing import Any

from themi import clock
from themi.accounts import AccountStore, LinkedAccount
from themi.accounts.connections import lost_access
from themi.channels.outbox import Outbox
from themi.localtime import to_utc_iso
from themi.mail.message import Message
from themi.mail.service import (
    AccessLost,
    Mailbox,
    MailError,
    MailService,
    PlaceGone,
    SlowDown,
)
from themi.mail.tracking import as_json

log = logging.getLogger(__name__)

POLL_EVERY = timedelta(minutes=3)
ERROR_BACKOFF = (
    timedelta(minutes=5),
    timedelta(minutes=15),
    timedelta(hours=1),
    timedelta(hours=3),
)
TABS_EVERY = timedelta(days=1)  # how often which tabs an account shows is checked again


class EmailNotFound(Exception):
    pass


@dataclass(frozen=True)
class EmailReceived:
    account: LinkedAccount
    email_id: int  # row in `emails`
    message: Message
    initial: bool  # found by a first sync (older mail), not newly arrived

    @property
    def member_id(self) -> int:
        return self.account.member_id


EmailListener = Callable[[EmailReceived], Awaitable[None]]
# Mail dealt with elsewhere: (account, row in `emails`, "archived" | "read" | "deleted").
HandledListener = Callable[[LinkedAccount, int, str], Awaitable[None]]
# An account turned out to show some tab's mail in its main inbox (it isn't a tab there).
TabsListener = Callable[[LinkedAccount], Awaitable[None]]


class MailHub:
    def __init__(self, store: AccountStore, outbox: Outbox) -> None:
        self.store = store
        self.db = store.db
        self.outbox = outbox
        self.services: dict[str, MailService] = {}
        self.listeners: list[EmailListener] = []
        self.handled_listeners: list[HandledListener] = []
        self.tabs_listeners: list[TabsListener] = []

    # ----- the services ---------------------------------------------------------------

    def register(self, service: MailService) -> None:
        self.services[service.name] = service

    def service_of(self, account: LinkedAccount) -> MailService:
        service = self.services.get(account.provider)
        if service is None:
            raise MailError(f"{account.provider} mail isn't on in this Themi")
        return service

    def mailbox(self, account_id: int) -> Mailbox:
        account = self.store.get_linked_account(account_id)
        return self.service_of(account).mailbox(account)

    def can_archive(self, account_id: int) -> bool:
        """Whether archiving is worth offering for this account's mail (IN8c)."""
        account = self.store.get_linked_account(account_id)
        service = self.services.get(account.provider)
        return service is not None and service.can_archive(account)

    def can_send(self, account_id: int) -> bool:
        account = self.store.get_linked_account(account_id)
        service = self.services.get(account.provider)
        return service is not None and service.can.sends

    # ----- scheduling -----------------------------------------------------------------

    def due_accounts(self) -> list[LinkedAccount]:
        now = to_utc_iso(clock.now())
        rows = self.db.query(
            "SELECT a.id FROM linked_accounts a JOIN account_uses u ON u.account_id = a.id "
            "WHERE u.use = 'mail' AND u.switched_on = 1 "
            "AND a.enabled = 1 AND (u.poll_after IS NULL OR u.poll_after <= ?) "
            # MG8: not a held member's (her account has moved away): nothing new lands here
            "AND a.member_id NOT IN (SELECT id FROM members WHERE held_until IS NOT NULL) "
            "ORDER BY a.id",
            (now,),
        )
        return [self.store.get_linked_account(r["id"]) for r in rows]

    async def poll_all(self, service: str | None = None) -> int:
        """Scheduler job: sync every account that's due, of one service or of all. Returns
        new messages found."""
        found = 0
        for account in self.due_accounts():
            if account.provider in self.services and service in (None, account.provider):
                found += await self.poll(account)
        return found

    async def poll(self, account: LinkedAccount) -> int:
        """Sync one account; never raises. Returns how many new messages it found."""
        name = self.service_of(account).title
        try:
            found = await self._sync(account)
        except AccessLost:
            await self._lost_access(account)
            return 0
        except SlowDown as exc:
            self._back_off(account, timedelta(seconds=exc.seconds) if exc.seconds else None)
            log.info("%s rate-limited account %s; waiting", name, account.id)
            return 0
        except MailError as exc:
            self._back_off(account)
            log.warning("Syncing %s account %s failed: %s", name, account.id, exc)
            return 0
        except Exception:
            self._back_off(account)
            log.exception("Syncing %s account %s failed unexpectedly", name, account.id)
            return 0
        self.store.account_synced(account.id, clock.now() + POLL_EVERY)
        return found

    def _back_off(self, account: LinkedAccount, wait: timedelta | None = None) -> None:
        failures = self.store.account_reading(account.id).failures
        delay = wait if wait is not None else ERROR_BACKOFF[min(failures, len(ERROR_BACKOFF) - 1)]
        self.store.account_sync_failed(account.id, clock.now() + max(delay, POLL_EVERY))

    async def _lost_access(self, account: LinkedAccount) -> None:
        words = self.service_of(account).link_again
        await lost_access(self.store, self.outbox, account, words)

    # ----- syncing --------------------------------------------------------------------

    async def _sync(self, account: LinkedAccount) -> int:
        place = self.store.account_reading(account.id).place
        mailbox = self.mailbox(account.id)
        if place is None:
            found = await self._first(account, mailbox)
        else:
            try:
                found = await self._since(account, mailbox, place)
            except PlaceGone:
                log.info("The place in account %s expired; resyncing", account.id)
                found = await self._first(account, mailbox)
        if self.service_of(account).can.tabs:
            await self._learn_tabs(account, mailbox)
        return found

    async def _first(self, account: LinkedAccount, mailbox: Mailbox) -> int:
        started = await mailbox.start()
        found = 0
        for message_id in started.recent:
            found += await self._take(account, mailbox, message_id, initial=True)
        self.store.account_synced_to(account.id, started.place)
        return found

    async def _since(self, account: LinkedAccount, mailbox: Mailbox, place: str) -> int:
        changes = await mailbox.changes(place)
        found = 0
        for message_id in changes.new:
            found += await self._take(account, mailbox, message_id, initial=False)
        for message_id, how in changes.handled:
            await self._handled(account, message_id, how)
        self.store.account_synced_to(account.id, changes.place)
        return found

    async def _handled(self, account: LinkedAccount, message_id: str, how: str) -> None:
        email_id = self.db.scalar(
            "SELECT id FROM emails WHERE account_id = ? AND service_id = ?",
            (account.id, message_id),
        )
        if email_id is None:
            return
        first = self.db.scalar("SELECT copy_of FROM emails WHERE id = ?", (email_id,))
        if how in ("archived", "deleted"):
            self._now(email_id, in_inbox=False)
        if how in ("read", "deleted"):
            self._now(email_id, unread=False)
        if first is not None:  # IN3b: they've dealt with the message the features know
            email_id = first
            account = self.store.get_linked_account(self._row(first)["account_id"])
        for listener in self.handled_listeners:
            try:
                await listener(account, email_id, how)
            except Exception:
                log.exception("A handled-email listener failed for email %s", email_id)

    def _now(
        self, email_id: int, *, in_inbox: bool | None = None, unread: bool | None = None
    ) -> None:
        self.db.execute(
            "UPDATE emails SET in_inbox = COALESCE(?, in_inbox), unread = COALESCE(?, unread) "
            "WHERE id = ?",
            (in_inbox, unread, email_id),
        )

    async def _take(
        self, account: LinkedAccount, mailbox: Mailbox, message_id: str, *, initial: bool
    ) -> int:
        if self.db.one(
            "SELECT 1 FROM emails WHERE account_id = ? AND service_id = ?",
            (account.id, message_id),
        ):
            return 0
        message = await mailbox.fetch(message_id)
        if message is None:  # deleted before we got to it
            return 0
        if self._renamed(account, message):
            return 0
        first = self._first_copy(account, message)
        email_id = self._store(account, message, initial, first)
        if email_id is None or first is not None:
            return 0
        event = EmailReceived(account, email_id, message, initial)
        for listener in self.listeners:
            try:
                await listener(event)
            except Exception:
                log.exception("An EmailReceived listener failed for email %s", email_id)
        return 1

    def _renamed(self, account: LinkedAccount, m: Message) -> bool:
        """IN8a: mail this account has already, under another id: the service renumbered its
        inbox, or the person put it back there in their own app. Its row takes the new id, and
        nobody hears of it again. As for `_first_copy`, the Message-ID alone isn't enough."""
        if self.service_of(account).can.keeps_id or not m.message_id_header:
            return False
        email_id = self.db.scalar(
            "SELECT id FROM emails WHERE account_id = ? AND message_id_header = ? "
            "AND from_address = ? AND subject = ? ORDER BY id DESC LIMIT 1",
            (account.id, m.message_id_header, m.from_address, m.subject),
        )
        if email_id is None:
            return False
        self._moved(email_id, m.id, in_inbox=m.in_inbox)
        self._now(email_id, unread=m.unread)
        return True

    def _first_copy(self, account: LinkedAccount, m: Message) -> int | None:
        """IN3b: this message as it came to another account of the same person's. Its sender
        and subject have to match too: a sender chooses the Message-ID, and could use an old
        one to hide a new message."""
        if not m.message_id_header:
            return None
        return self.db.scalar(
            "SELECT e.id FROM emails e JOIN linked_accounts a ON a.id = e.account_id "
            "WHERE e.message_id_header = ? AND e.from_address = ? AND e.subject = ? "
            "AND a.member_id = ? AND a.id != ? AND e.copy_of IS NULL ORDER BY e.id LIMIT 1",
            (m.message_id_header, m.from_address, m.subject, account.member_id, account.id),
        )

    def _store(
        self, account: LinkedAccount, m: Message, initial: bool, copy_of: int | None = None
    ) -> int | None:
        before = self.db.scalar("SELECT total_changes()")
        email_id = self.db.execute(
            "INSERT OR IGNORE INTO emails (account_id, service_id, thread_id, message_id_header, "
            "from_address, from_name, to_addresses, subject, snippet, body_text, in_inbox, "
            "unread, tab, labels, attachments, received_at, created_at, initial, tracking, "
            "copy_of, triage_status, web_link) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                account.id,
                m.id,
                m.thread_id,
                m.message_id_header or None,
                m.from_address,
                m.from_name,
                json.dumps(list(m.to)),
                m.subject,
                m.snippet,
                m.text,
                int(m.in_inbox),
                int(m.unread),
                m.tab,
                json.dumps(list(m.labels)),
                json.dumps(
                    [
                        {"filename": a.filename, "mime_type": a.mime_type, "size": a.size}
                        for a in m.attachments
                    ]
                ),
                to_utc_iso(m.received_at),
                to_utc_iso(clock.now()),
                int(initial),
                as_json(m.tracking),  # PT1, PD1
                copy_of,
                "pending" if copy_of is None else "done",  # a copy has nothing to sort
                m.web_link,
            ),
        )
        if self.db.scalar("SELECT total_changes()") == before:
            return None  # stored by a concurrent poll
        return email_id

    # ----- the main inbox, and the tabs an account shows --------------------------------

    def tabs_shown(self, account_id: int) -> frozenset[str]:
        """The tabs this account shows apart from its main inbox. Gmail sorts mail by category
        whether or not its tab is on; with Updates off, Updates mail is in Primary (Michael's
        ten unread, 2026-10-29). Not known yet: a tab, as F16d had it."""
        account = self.store.get_linked_account(account_id)
        service = self.services.get(account.provider)
        if service is None:
            return frozenset()
        known = json.loads(
            self.db.scalar("SELECT tabs FROM linked_accounts WHERE id = ?", (account_id,)) or "{}"
        )
        return frozenset(t for t in service.can.tabs if known.get(t, True))

    def in_main_inbox(self, row: dict[str, Any]) -> bool:
        """Whether a stored email is in the inbox its owner looks at: not archived, and not in
        a tab their account shows apart from it."""
        return bool(row["in_inbox"]) and row["tab"] not in self.tabs_shown(row["account_id"])

    async def still_in_main_inbox(self, email_id: int) -> bool:
        """The same, asked of the service now. Raises a `MailError` when it can't say."""
        row = self._row(email_id)
        message = await self.mailbox(row["account_id"]).fetch(row["service_id"])
        if message is None or not message.in_inbox:
            return False
        return message.tab not in self.tabs_shown(row["account_id"])

    async def _learn_tabs(self, account: LinkedAccount, mailbox: Mailbox) -> None:
        """Checked daily, and as soon as mail arrives in a tab not known yet. Any change goes
        to `tabs_listeners`."""
        tabs = self.service_of(account).can.tabs
        row = self.db.one(
            "SELECT tabs, tabs_checked_at FROM linked_accounts WHERE id = ?", (account.id,)
        )
        known: dict[str, bool] = json.loads(row["tabs"] or "{}") if row else {}
        checked = row["tabs_checked_at"] if row else None
        stale = checked is None or datetime.fromisoformat(checked) <= clock.now() - TABS_EVERY
        arrived = self.db.query(
            "SELECT DISTINCT tab FROM emails WHERE account_id = ? AND created_at >= ?",
            (account.id, checked or ""),
        )
        new = {r["tab"] for r in arrived if r["tab"] in tabs}
        wanted = tabs if stale else frozenset(new - set(known))
        if not wanted:
            return
        learned = {**known, **await mailbox.tabs_shown(wanted)}
        self.store.account_tabs_learned(account.id, learned)
        if any(not shown and known.get(t, True) for t, shown in learned.items()):
            log.info("Account %s shows some tabs' mail in its main inbox", account.id)
            for listener in self.tabs_listeners:
                try:
                    await listener(account)
                except Exception:
                    log.exception("A tabs listener failed for account %s", account.id)

    # ----- one email, by its row --------------------------------------------------------

    def first_since(self, account_id: int, since: datetime) -> datetime | None:
        """When the first new email came to an inbox after then (IN14)."""
        found = self.db.scalar(
            "SELECT MIN(received_at) FROM emails WHERE account_id = ? AND initial = 0 "
            "AND received_at >= ?",
            (account_id, to_utc_iso(since)),
        )
        return datetime.fromisoformat(found) if found else None

    def email(self, email_id: int) -> dict[str, Any] | None:
        return self.db.one("SELECT * FROM emails WHERE id = ?", (email_id,))

    def _row(self, email_id: int) -> dict[str, Any]:
        row = self.email(email_id)
        if row is None:
            raise EmailNotFound(f"email {email_id} is gone (account unlinked?)")
        return row

    def link(self, email_id: int) -> str | None:
        """The email on the web, or None: it's gone, or its service has no such page."""
        row = self.email(email_id)
        return self._link(row["account_id"], row["service_id"]) if row else None

    def link_to(self, reference: str) -> str | None:
        """The same, from what `Emails.reference` gave."""
        row = self.db.one("SELECT account_id FROM emails WHERE service_id = ?", (reference,))
        return self._link(row["account_id"], reference) if row else None

    def _link(self, account_id: int, service_id: str) -> str | None:
        account = self.store.get_linked_account(account_id)
        service = self.services.get(account.provider)
        if service is None or not service.can.web_link:
            return None
        kept = self.db.scalar(
            "SELECT web_link FROM emails WHERE account_id = ? AND service_id = ?",
            (account_id, service_id),
        )
        return str(kept) if kept else service.mailbox(account).link(service_id)

    async def mark_read(self, email_id: int) -> None:
        async def do(row: dict[str, Any], mailbox: Mailbox) -> None:
            await mailbox.mark_read(row["service_id"])
            self._now(row["id"], unread=False)

        await self._with_copies(email_id, do)

    async def archive(self, email_id: int) -> None:
        async def do(row: dict[str, Any], mailbox: Mailbox) -> None:
            after = await mailbox.archive(row["service_id"])
            self._moved(row["id"], after, in_inbox=False)

        await self._with_copies(email_id, do)

    async def put_back(self, email_id: int) -> None:
        async def do(row: dict[str, Any], mailbox: Mailbox) -> None:
            after = await mailbox.put_back(row["service_id"])
            self._moved(row["id"], after, in_inbox=True)

        await self._with_copies(email_id, do)

    async def _with_copies(
        self, email_id: int, do: Callable[[dict[str, Any], Mailbox], Awaitable[None]]
    ) -> None:
        """Do it to an email, then to its copies (IN3b). A copy that can't be reached is left:
        what was asked for is done, and nobody was told about the copy."""
        row = self._row(email_id)
        await do(row, self.mailbox(row["account_id"]))
        for copy in self.db.query("SELECT * FROM emails WHERE copy_of = ?", (email_id,)):
            try:
                await do(copy, self.mailbox(copy["account_id"]))
            except MailError as exc:
                log.info("Email %s's copy %s was left: %s", email_id, copy["id"], exc)

    def _moved(self, email_id: int, service_id: str, *, in_inbox: bool) -> None:
        """A service may give a message another id when it moves."""
        self.db.execute(
            "UPDATE emails SET service_id = ?, in_inbox = ? WHERE id = ?",
            (service_id, int(in_inbox), email_id),
        )

    async def label(self, email_id: int, name: str) -> None:
        row = self._row(email_id)
        await self.mailbox(row["account_id"]).label(row["service_id"], name)

    async def original(self, email_id: int) -> bytes | None:
        row = self._row(email_id)
        return await self.mailbox(row["account_id"]).original(row["service_id"])

    async def send(
        self, key: str, account_id: int, message: EmailMessage, thread_id: str | None = None
    ) -> None:
        """Send from this account, once for an action's `key` however often it's tried.

        The message's own Message-ID is noted before it goes. If Themi stopped, or the service
        didn't answer, before it could be noted as sent, the next try has that id: it looks for
        it in the account's sent mail first, where the service allows it."""
        account = self.store.get_linked_account(account_id)
        mailbox = self.mailbox(account_id)
        begun = self.db.one("SELECT * FROM email_sends WHERE idempotency_key = ?", (key,))
        if begun is not None and begun["sent"]:
            return
        message_id = begun["message_id"] if begun is not None else None
        if message_id is None:
            message_id = make_msgid(domain=account.address.split("@")[-1])
            self.db.execute(
                "INSERT INTO email_sends (idempotency_key, account_id, service_id, message_id, "
                "sent, sent_at) VALUES (?, ?, '', ?, 0, ?)",
                (key, account_id, message_id, to_utc_iso(clock.now())),
            )
        elif self.service_of(account).can.finds_sent and await mailbox.has_sent(message_id):
            self._noted_sent(key, "")
            return
        del message["Message-ID"]
        message["Message-ID"] = message_id
        self._noted_sent(key, await mailbox.send(message, thread_id))

    def _noted_sent(self, key: str, service_id: str) -> None:
        self.db.execute(
            "UPDATE email_sends SET sent = 1, service_id = ?, sent_at = ? "
            "WHERE idempotency_key = ?",
            (service_id, to_utc_iso(clock.now()), key),
        )

    def sent(self, key: str) -> bool:
        return bool(
            self.db.one("SELECT 1 FROM email_sends WHERE idempotency_key = ? AND sent = 1", (key,))
        )

    def last_synced(self, account_id: int) -> datetime | None:
        return self.store.account_reading(account_id).last_synced_at
