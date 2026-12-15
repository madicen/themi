"""Polling each linked Gmail account, and announcing new mail.

- First run: the inbox's last `INITIAL_SYNC_DAYS` days. The profile's history
  id is read before listing, so nothing that arrives meanwhile is missed.
- After that: `history.list` from the stored history id. The stored id moves
  only once every page has been read, so an interrupted sync resumes from where
  it last finished; mail already stored is never announced twice.
- A history id Gmail no longer has (about a week old) means a fresh first run.
- Every account is polled on its own: an error, rate limit or dead token for
  one never holds up the others. Errors back off; Gmail's Retry-After is honoured.
- A token Google no longer accepts disables the account and tells its owner,
  once, through the outbox. Linking it again clears that.

Each new message is stored in `emails` and passed to every `listeners`
callback as an `EmailReceived` (triage subscribes in prompt 23). Mail the person
archived, read or deleted in Gmail (idea #83) has its stored labels brought up to date
and goes to every `handled_listeners` callback as (account, email id, how).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from themi import clock
from themi.accounts import AccountStore, LinkedAccount
from themi.channels.outbox import Outbox, Priority
from themi.localtime import to_utc_iso
from themi_google.connectors.gmail.client import (
    GmailAuthError,
    GmailClient,
    GmailError,
    HistoryExpired,
    RateLimited,
)
from themi_google.connectors.gmail.parse import TABS, GmailMessage, parse_message
from themi_google.connectors.google import GoogleAccounts, TokenRevoked
from themi_google.tracking import as_json

log = logging.getLogger(__name__)

INITIAL_SYNC_DAYS = 7
INITIAL_SYNC_LIMIT = 200
POLL_EVERY = timedelta(minutes=3)
ERROR_BACKOFF = (
    timedelta(minutes=5),
    timedelta(minutes=15),
    timedelta(hours=1),
    timedelta(hours=3),
)
RELINK_ALERT = (
    "Themi can't read {address} any more: Google stopped accepting its link. Sending "
    "/link gmail and choosing that address again would fix it, whenever it suits."
)


@dataclass(frozen=True)
class EmailReceived:
    account: LinkedAccount
    email_id: int  # row in `emails`
    message: GmailMessage
    initial: bool  # found by a first sync (older mail), not newly arrived

    @property
    def member_id(self) -> int:
        return self.account.member_id


EmailListener = Callable[[EmailReceived], Awaitable[None]]
# Mail dealt with in Gmail: (account, row in `emails`, "archived" | "read" | "deleted").
HandledListener = Callable[[LinkedAccount, int, str], Awaitable[None]]
# An account turned out to show some category's mail in Primary (it isn't a tab there).
TabsListener = Callable[[LinkedAccount], Awaitable[None]]
TABS_EVERY = timedelta(days=1)  # how often which tabs an account shows is checked again


class GmailSync:
    def __init__(self, store: AccountStore, google: GoogleAccounts, outbox: Outbox) -> None:
        self.store = store
        self.db = store.db
        self.google = google
        self.outbox = outbox
        self.listeners: list[EmailListener] = []
        self.handled_listeners: list[HandledListener] = []
        self.tabs_listeners: list[TabsListener] = []

    def client(self, account_id: int) -> GmailClient:
        client = GmailClient(
            self.google.oauth.config.gmail_url,
            lambda: self.google.access_token(account_id),
            lambda: self.google.forget_access_token(account_id),
        )
        client.tally = self.google.tally  # UC3
        return client

    # ----- scheduling ---------------------------------------------------------

    def due_accounts(self) -> list[LinkedAccount]:
        now = to_utc_iso(clock.now())
        rows = self.db.query(
            "SELECT id FROM linked_accounts WHERE provider = 'gmail' AND watched = 1 "
            "AND enabled = 1 AND (poll_after IS NULL OR poll_after <= ?) "
            # MG8: not a held member's (her account has moved away): nothing new lands here
            "AND member_id NOT IN (SELECT id FROM members WHERE held_until IS NOT NULL) "
            "ORDER BY id",
            (now,),
        )
        return [self.store.get_linked_account(r["id"]) for r in rows]

    async def poll_all(self) -> int:
        """Scheduler job: sync every account that's due. Returns new messages found."""
        found = 0
        for account in self.due_accounts():
            found += await self.poll(account)
        return found

    async def poll(self, account: LinkedAccount) -> int:
        """Sync one account; never raises. Returns how many new messages it found."""
        try:
            found = await self._sync(account)
        except (TokenRevoked, GmailAuthError):
            await self._lost_access(account)
            return 0
        except RateLimited as exc:
            wait = timedelta(seconds=exc.retry_after) if exc.retry_after else None
            self._back_off(account, wait)
            log.info("Gmail rate-limited account %s; waiting", account.id)
            return 0
        except GmailError as exc:
            self._back_off(account)
            log.warning("Syncing Gmail account %s failed: %s", account.id, exc)
            return 0
        except Exception:
            self._back_off(account)
            log.exception("Syncing Gmail account %s failed unexpectedly", account.id)
            return 0
        self.db.execute(
            "UPDATE linked_accounts SET last_synced_at = ?, poll_after = ?, poll_failures = 0 "
            "WHERE id = ?",
            (to_utc_iso(clock.now()), to_utc_iso(clock.now() + POLL_EVERY), account.id),
        )
        return found

    def _back_off(self, account: LinkedAccount, wait: timedelta | None = None) -> None:
        failures = self.db.scalar(
            "SELECT poll_failures FROM linked_accounts WHERE id = ?", (account.id,)
        )
        delay = wait if wait is not None else ERROR_BACKOFF[min(failures, len(ERROR_BACKOFF) - 1)]
        self.db.execute(
            "UPDATE linked_accounts SET poll_failures = poll_failures + 1, poll_after = ? "
            "WHERE id = ?",
            (to_utc_iso(clock.now() + max(delay, POLL_EVERY)), account.id),
        )

    async def _lost_access(self, account: LinkedAccount) -> None:
        self.store.set_linked_account_enabled(account.id, False)
        already = self.db.scalar(
            "SELECT alerted_at FROM linked_accounts WHERE id = ?", (account.id,)
        )
        if already:
            return
        self.db.execute(
            "UPDATE linked_accounts SET alerted_at = ? WHERE id = ?",
            (to_utc_iso(clock.now()), account.id),
        )
        member = self.store.get_member(account.member_id)
        await self.outbox.send(
            member,
            RELINK_ALERT.format(address=account.address),
            priority=Priority.NORMAL,
            kind="system",  # once per loss: `alerted_at` is cleared only by linking again
        )
        log.warning("Lost access to Gmail account %s; told its owner", account.id)

    # ----- syncing ------------------------------------------------------------

    async def _sync(self, account: LinkedAccount) -> int:
        history_id = self.db.scalar(
            "SELECT history_id FROM linked_accounts WHERE id = ?", (account.id,)
        )
        if history_id is None:
            found = await self._initial(account)
        else:
            try:
                found = await self._incremental(account, history_id)
            except HistoryExpired:
                log.info("Gmail history for account %s expired; resyncing", account.id)
                found = await self._initial(account)
        await self._learn_tabs(account, self.client(account.id))
        return found

    async def _initial(self, account: LinkedAccount) -> int:
        client = self.client(account.id)
        start = str((await client.profile())["historyId"])
        ids: list[str] = []
        page: str | None = None
        while len(ids) < INITIAL_SYNC_LIMIT:
            batch, page = await client.list_messages(
                f"newer_than:{INITIAL_SYNC_DAYS}d", page_token=page
            )
            ids.extend(batch)
            if not page:
                break
        found = 0
        for message_id in reversed(ids[:INITIAL_SYNC_LIMIT]):  # oldest first
            found += await self._take(account, client, message_id, initial=True)
        self._set_history(account, start)
        return found

    async def _incremental(self, account: LinkedAccount, history_id: str) -> int:
        client = self.client(account.id)
        found, page, latest = 0, None, history_id
        while True:
            result = await client.history(history_id, page_token=page)
            for message_id in result.added:
                found += await self._take(account, client, message_id, initial=False)
            for message_id, how in result.handled:
                await self._handled(account, message_id, how)
            latest = result.history_id
            page = result.next_page
            if not page:
                break
        self._set_history(account, latest)
        return found

    # ----- which of Gmail's tabs an account shows ------------------------------------

    def tabs_shown(self, account_id: int) -> frozenset[str]:
        """The category labels that are tabs for this account. Gmail labels mail by category
        whether or not its tab is on; with Updates off, Updates mail is in Primary (Michael's
        ten unread, 2026-10-29). Not known yet: a tab, as F16d had it."""
        known = json.loads(
            self.db.scalar("SELECT gmail_tabs FROM linked_accounts WHERE id = ?", (account_id,))
            or "{}"
        )
        return frozenset(t for t in TABS if known.get(t, True))

    async def _learn_tabs(self, account: LinkedAccount, client: GmailClient) -> None:
        """Ask Gmail's own search: a category whose inbox mail comes up under
        "category:primary" isn't a tab. Checked daily, and as soon as mail arrives with a
        category not known yet. Any change goes to `tabs_listeners`."""
        row = self.db.one(
            "SELECT gmail_tabs, gmail_tabs_checked_at FROM linked_accounts WHERE id = ?",
            (account.id,),
        )
        known: dict[str, bool] = json.loads(row["gmail_tabs"] or "{}") if row else {}
        checked = row["gmail_tabs_checked_at"] if row else None
        stale = checked is None or datetime.fromisoformat(checked) <= clock.now() - TABS_EVERY
        arrived = self.db.query(
            "SELECT labels FROM emails WHERE account_id = ? AND created_at >= ?",
            (account.id, checked or ""),
        )
        new = {t for r in arrived for t in json.loads(r["labels"] or "[]") if t in TABS}
        wanted = set(TABS) if stale else new - set(known)
        if not wanted:
            return
        learned = dict(known)
        for tab in sorted(wanted):
            in_primary, _ = await client.list_messages(query="in:inbox category:primary", label=tab)
            if in_primary:
                learned[tab] = False
                continue
            in_inbox, _ = await client.list_messages(query="in:inbox", label=tab)
            if in_inbox:
                learned[tab] = True
        self.db.execute(
            "UPDATE linked_accounts SET gmail_tabs = ?, gmail_tabs_checked_at = ? WHERE id = ?",
            (json.dumps(learned, sort_keys=True), to_utc_iso(clock.now()), account.id),
        )
        if any(not shown and known.get(t, True) for t, shown in learned.items()):
            log.info("Gmail account %s shows some category mail in Primary", account.id)
            for listener in self.tabs_listeners:
                try:
                    await listener(account)
                except Exception:
                    log.exception("A tabs listener failed for account %s", account.id)

    async def _handled(self, account: LinkedAccount, message_id: str, how: str) -> None:
        row = self.db.one(
            "SELECT id, labels FROM emails WHERE account_id = ? AND gmail_id = ?",
            (account.id, message_id),
        )
        if row is None:
            return
        gone = {"archived": {"INBOX"}, "read": {"UNREAD"}, "deleted": {"INBOX", "UNREAD"}}[how]
        labels = [label for label in json.loads(row["labels"] or "[]") if label not in gone]
        self.db.execute(
            "UPDATE emails SET labels = ? WHERE id = ?", (json.dumps(labels), row["id"])
        )
        for listener in self.handled_listeners:
            try:
                await listener(account, row["id"], how)
            except Exception:
                log.exception("A handled-email listener failed for email %s", row["id"])

    def _set_history(self, account: LinkedAccount, history_id: str) -> None:
        self.db.execute(
            "UPDATE linked_accounts SET history_id = ? WHERE id = ?", (history_id, account.id)
        )

    async def _take(
        self, account: LinkedAccount, client: GmailClient, message_id: str, *, initial: bool
    ) -> int:
        if self.db.one(
            "SELECT 1 FROM emails WHERE account_id = ? AND gmail_id = ?", (account.id, message_id)
        ):
            return 0
        raw = await client.get_message(message_id)
        if raw is None:  # deleted before we got to it
            return 0
        message = parse_message(raw)
        email_id = self._store(account, message, initial)
        if email_id is None:
            return 0
        event = EmailReceived(account, email_id, message, initial)
        for listener in self.listeners:
            try:
                await listener(event)
            except Exception:
                log.exception("An EmailReceived listener failed for email %s", email_id)
        return 1

    def _store(self, account: LinkedAccount, m: GmailMessage, initial: bool) -> int | None:
        before = self.db.scalar("SELECT total_changes()")
        email_id = self.db.execute(
            "INSERT OR IGNORE INTO emails (account_id, gmail_id, thread_id, message_id_header, "
            "from_address, from_name, to_addresses, subject, snippet, body_text, labels, "
            "attachments, received_at, created_at, initial, tracking) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
                json.dumps(list(m.label_ids)),
                json.dumps(
                    [
                        {"filename": a.filename, "mime_type": a.mime_type, "size": a.size}
                        for a in m.attachments
                    ]
                ),
                to_utc_iso(m.received_at),
                to_utc_iso(clock.now()),
                int(initial),
                as_json(m.tracking),  # PT1, PD1: the numbers, each with the one link that held it
            ),
        )
        if self.db.scalar("SELECT total_changes()") == before:
            return None  # stored by a concurrent poll
        return email_id

    # ----- reading back -------------------------------------------------------

    def email(self, email_id: int) -> dict | None:
        return self.db.one("SELECT * FROM emails WHERE id = ?", (email_id,))

    def last_synced(self, account_id: int) -> datetime | None:
        value = self.db.scalar(
            "SELECT last_synced_at FROM linked_accounts WHERE id = ?", (account_id,)
        )
        return datetime.fromisoformat(value) if value else None
