"""The nightly backup, as a scheduler job.

It runs hourly but only backs up when the last good backup is more than 23
hours old, so a restart never skips a night or doubles one. Each attempt is
recorded in `backup_runs`. If backups keep failing and the last good one is
over two days old, the admins get one message a day about it. Backups to storage
and to a folder (TP10) are a job each, so one failing never hides the other.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from themi import clock
from themi.accounts import AccountStore, Role
from themi.backup.folder import FolderError
from themi.backup.snapshots import Backups
from themi.channels.outbox import Outbox, Priority
from themi.localtime import to_utc_iso
from themi.outside import Home, host_of

log = logging.getLogger(__name__)

EVERY = timedelta(hours=23)
WARN_AFTER = timedelta(days=2)
KEPT_HOME_TEXT = (  # TP3
    "Private is on, and Themi's backups are set to go to storage outside your home, so they've "
    "stopped. The ones already there stay as they are. Storage at home works."
)
FAILING_TEXT = (
    "Themi's nightly backups haven't worked since {since}. The server log has the details; "
    "`themi backup` on the server tries one by hand."
)
FOLDER_FAILING_TEXT = (  # TP10
    "Themi's backups to its folder haven't worked since {since}. The drive may not be plugged "
    "in, or it may be full. `themi backup` on the server says what's wrong. (After plugging a "
    "drive back in, Themi may need a restart to see it.)"
)


class BackupJob:
    def __init__(
        self,
        store: AccountStore,
        backups: Backups,
        outbox: Outbox | None,
        *,
        home: Home | None = None,
    ) -> None:
        """`outbox` None: nobody is told about failures (a by-hand `themi backup`).
        `home` (TP3): Private is on, so backups go only to storage at home."""
        self.home = home
        self.store = store
        self.db = store.db
        self.backups = backups
        self.outbox = outbox

    def last_success(self) -> datetime | None:
        value = self.db.scalar(
            "SELECT MAX(finished_at) FROM backup_runs WHERE status = 'ok' AND place = ?",
            (self.backups.place,),
        )
        return datetime.fromisoformat(value) if value else None

    async def run(self) -> str:
        """Scheduler job. Returns what happened, for the log."""
        last = self.last_success()
        if last is not None and clock.now() - last < EVERY:
            return "not due"
        if not await self.may_go():
            return "kept home"
        return await self.backup_now()

    async def may_go(self) -> bool:
        """TP3: whether Private lets a backup go where they're set to go. Said once to each
        admin when it doesn't, since the last good backup only gets older."""
        s3 = self.backups.config.s3
        if s3 is None:  # TP10: a folder is at home
            return True
        endpoint = s3.endpoint
        if self.home is None or await self.home.check(endpoint):
            return True
        if self.outbox is not None:
            for member in self.store.list_members():
                if member.role is Role.ADMIN:
                    await self.outbox.send(
                        member,
                        KEPT_HOME_TEXT,
                        priority=Priority.NORMAL,
                        kind="system",
                        dedupe_key=f"backup-kept-home:{host_of(endpoint)}",
                    )
        return False

    async def backup_now(self) -> str:
        run_id = self.db.execute(
            "INSERT INTO backup_runs (started_at, place) VALUES (?, ?)",
            (to_utc_iso(clock.now()), self.backups.place),
        )
        try:
            snapshot = await self.backups.create(self.db)
            pruned = await self.backups.prune()
        except Exception as exc:
            if isinstance(exc, FolderError):  # a drive that's out: tried again each hour
                log.warning("The backup to the folder failed: %s", exc)
            else:
                log.exception("The nightly backup failed")
            self.db.execute(
                "UPDATE backup_runs SET status = 'failed', finished_at = ?, error = ? WHERE id = ?",
                (to_utc_iso(clock.now()), f"{type(exc).__name__}: {exc}"[:500], run_id),
            )
            await self._warn_if_stale()
            return "failed"
        self.db.execute(
            "UPDATE backup_runs SET status = 'ok', finished_at = ?, snapshot = ?, size = ?, "
            "pruned = ? WHERE id = ?",
            (to_utc_iso(clock.now()), snapshot.key, snapshot.size, len(pruned), run_id),
        )
        return f"saved {snapshot.key}"

    async def _warn_if_stale(self) -> None:
        if self.outbox is None:
            return
        last = self.last_success()
        first = self.db.scalar(
            "SELECT MIN(started_at) FROM backup_runs WHERE place = ?", (self.backups.place,)
        )
        since = last or (datetime.fromisoformat(first) if first else clock.now())
        if clock.now() - since < WARN_AFTER:
            return
        folder = self.backups.place == "folder"
        text = FOLDER_FAILING_TEXT if folder else FAILING_TEXT
        key = "backup-failing:folder" if folder else "backup-failing"
        when = since.date().isoformat() if last else "they started"
        for member in self.store.list_members():
            if member.role is not Role.ADMIN:
                continue
            await self.outbox.send(
                member,
                text.format(since=when),
                priority=Priority.NORMAL,
                kind="system",
                dedupe_key=f"{key}:{clock.now().date().isoformat()}",
            )
