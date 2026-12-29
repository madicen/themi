"""Backups end to end: a real SQLite database, encrypted, to a fake S3 over HTTP, and back."""

from __future__ import annotations

import base64
import errno
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from tests.fakes.s3_api import FakeS3
from tests.fixtures.family import SeededFamily
from themi import clock
from themi.backup import (
    BackupConfig,
    BackupError,
    Backups,
    FolderClient,
    FolderError,
    S3Error,
    places,
)
from themi.backup.folder import MARKER
from themi.backup.job import BackupJob
from themi.backup.s3 import S3Client
from themi.backup.snapshots import Snapshot, to_prune
from themi.cli import main
from themi.storage import open_database
from themi.storage.secrets import Cipher, DecryptionError, Secret, generate_key
from themi_home.pantry import PantrySettings

NOW = datetime(2026, 10, 25, 10, 0, tzinfo=UTC)


@pytest.fixture
def backups(family: SeededFamily, fake_s3: FakeS3, frozen_clock: datetime) -> Backups:
    return Backups(BackupConfig(fake_s3.config()), family.store.cipher)


def seed_secrets(family: SeededFamily) -> None:
    family.store.add_linked_account(
        family.erin, family.erin.id, "google", "erin@gmail.com", Secret("1//refresh-token-xyz")
    )


# ----- the round trip ----------------------------------------------------------------


async def test_backup_and_restore_round_trip(
    family: SeededFamily, backups: Backups, tmp_path: Path
) -> None:
    seed_secrets(family)
    snapshot = await backups.create(family.db)
    assert snapshot.key.startswith("themi/themi-") and snapshot.key.endswith(".sqlite.gz.enc")
    assert [s.key for s in await backups.snapshots()] == [snapshot.key]

    target = tmp_path / "restored" / "themi.db"
    dry = await backups.restore("latest", target, dry_run=True)
    assert dry.integrity == "ok" and dry.counts["members"] == 2
    assert not target.exists()  # a dry run changes nothing

    report = await backups.restore(snapshot.key.split("/")[-1], target, dry_run=False)
    assert report.restored_to == target and report.previous_moved_to is None
    restored = open_database(target)
    names = {r["name"] for r in restored.query("SELECT name FROM members")}
    assert names == {"Erin", "Husband"}
    # Secrets come back still encrypted, and the same key opens them.
    from themi.accounts import AccountStore

    store = AccountStore(restored, family.store.cipher)
    (account,) = store.linked_accounts(family.erin.id)
    assert store.refresh_token(account.id).reveal() == "1//refresh-token-xyz"


async def test_restoring_over_a_database_keeps_the_old_one(
    family: SeededFamily, backups: Backups, tmp_path: Path
) -> None:
    await backups.create(family.db)
    target = tmp_path / "themi.db"
    target.write_bytes(b"the old database")
    Path(f"{target}-wal").write_bytes(b"old journal")
    report = await backups.restore("latest", target, dry_run=False)
    assert report.previous_moved_to is not None
    assert report.previous_moved_to.read_bytes() == b"the old database"
    assert not Path(f"{target}-wal").exists()  # the old journal can't replay onto it
    assert open_database(target).scalar("SELECT COUNT(*) FROM members") == 2


async def test_the_snapshot_has_no_plaintext(
    family: SeededFamily, backups: Backups, fake_s3: FakeS3
) -> None:
    seed_secrets(family)
    family.store.save_household(family.erin, PantrySettings, staples=("olive oil", "cardamom pods"))
    # Fernet tokens are base64 text, so a short word like "Erin" turns up in a 68 KB token
    # by chance about 1 run in 250. Each needle is looked for in the decoded ciphertext of
    # two snapshots (each has a fresh IV): a real leak is in both, a coincidence isn't.
    sealed = []
    for _ in range(2):
        snapshot = await backups.create(family.db)
        stored = fake_s3.objects[snapshot.key]
        assert stored.startswith(b"gAAAAA")  # a Fernet token
        assert b"SQLite format 3" not in stored and b"erin@gmail.com" not in stored
        sealed.append(base64.urlsafe_b64decode(stored))
        clock.advance(timedelta(seconds=1))  # the second snapshot gets its own name
    for needle in (
        b"SQLite format 3", b"Erin", b"Husband", b"cardamom", b"erin@gmail.com",
        b"refresh-token-xyz",
    ):  # fmt: skip
        assert not all(needle in raw for raw in sealed), needle


async def test_a_snapshot_needs_the_same_key(
    family: SeededFamily, backups: Backups, fake_s3: FakeS3, tmp_path: Path
) -> None:
    await backups.create(family.db)
    stranger = Backups(BackupConfig(fake_s3.config()), Cipher(generate_key()))
    with pytest.raises(DecryptionError, match="wrong THEMI_SECRET_KEY"):
        await stranger.restore("latest", tmp_path / "x.db", dry_run=True)
    fake_s3.objects[next(iter(fake_s3.objects))] = b"gAAAAAtampered"
    with pytest.raises(DecryptionError):
        await backups.restore("latest", tmp_path / "x.db", dry_run=True)


async def test_a_snapshot_from_a_newer_themi_is_refused(
    family: SeededFamily, backups: Backups, tmp_path: Path
) -> None:
    family.db.execute(
        "INSERT INTO schema_version (version, name, applied_at) VALUES (9999, 'future', 'x')"
    )
    await backups.create(family.db)
    with pytest.raises(BackupError, match="newer Themi"):
        await backups.restore("latest", tmp_path / "x.db", dry_run=False)
    assert not (tmp_path / "x.db").exists()


async def test_unknown_snapshot_names_and_empty_storage(backups: Backups, tmp_path: Path) -> None:
    with pytest.raises(BackupError, match="no snapshots"):
        await backups.find("latest")


# ----- retention ---------------------------------------------------------------------


def snapshot_at(days_ago: float) -> Snapshot:
    taken = NOW - timedelta(days=days_ago)
    return Snapshot(f"themi/themi-{taken.strftime('%Y%m%dT%H%M%SZ')}.sqlite.gz.enc", taken, 1)


def test_retention_keeps_thirty_days_and_always_the_newest() -> None:
    snaps = [snapshot_at(d) for d in (0.5, 10, 29.9, 30.1, 45, 90)]
    assert [round((NOW - s.taken_at).days) for s in to_prune(snaps, NOW, 30)] == [30, 45, 90]
    only_old = [snapshot_at(d) for d in (40, 50)]
    assert to_prune(only_old, NOW, 30) == [only_old[1]]  # the newest stays, however old
    assert to_prune([], NOW, 30) == []


async def test_pruning_deletes_old_snapshots_and_leaves_other_files(
    backups: Backups, fake_s3: FakeS3, frozen_clock: datetime
) -> None:
    def name(days: int) -> str:
        taken = frozen_clock - timedelta(days=days)
        return f"themi/themi-{taken.strftime('%Y%m%dT%H%M%SZ')}.sqlite.gz.enc"

    for days in (1, 31, 60):
        fake_s3.put_object(name(days), b"x")
    fake_s3.put_object("themi/notes.txt", b"not a snapshot")
    fake_s3.page_size = 2  # listing pages through
    pruned = await backups.prune()
    assert len(pruned) == 2
    assert sorted(fake_s3.objects) == ["themi/notes.txt", name(1)]


async def test_storage_errors_are_reported_plainly(backups: Backups, fake_s3: FakeS3) -> None:
    fake_s3.fail("list", 503)
    with pytest.raises(S3Error, match="HTTP 503: SlowDown"):
        await backups.snapshots()
    bad = S3Client(fake_s3.config(secret="wrong"))
    with pytest.raises(S3Error, match="SignatureDoesNotMatch"):
        await bad.list("themi/")


# ----- the nightly job ---------------------------------------------------------------


async def test_the_nightly_job_backs_up_once_a_day(
    family: SeededFamily, backups: Backups, fake_s3: FakeS3, frozen_clock: datetime
) -> None:
    sent: list[str] = []

    class Outbox:
        async def send(self, member, text, **kwargs):  # type: ignore[no-untyped-def]
            sent.append(text)

    job = BackupJob(family.store, backups, Outbox())  # type: ignore[arg-type]
    assert (await job.run()).startswith("saved themi/")
    assert await job.run() == "not due"
    clock.advance(timedelta(hours=23, minutes=5))
    assert (await job.run()).startswith("saved")
    assert len(fake_s3.objects) == 2

    # Storage goes away: failures are recorded; after two days the admin hears, once a day.
    fake_s3.fail("put", 503, times=100)
    for _ in range(3 * 24):
        clock.advance(timedelta(hours=1))
        await job.run()
    runs = family.db.query("SELECT status, error FROM backup_runs ORDER BY id")
    assert runs[0]["status"] == runs[1]["status"] == "ok"
    assert {r["status"] for r in runs[2:]} == {"failed"}
    assert "S3Error" in runs[-1]["error"]
    assert sent and all(t.startswith("Themi's nightly backups haven't worked since") for t in sent)


# ----- the command line --------------------------------------------------------------


def test_the_cli_backs_up_lists_and_restores(
    fake_s3: FakeS3, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    db_path = tmp_path / "data" / "themi.db"
    env = {
        "THEMI_SECRET_KEY": generate_key(),
        "THEMI_DB_PATH": str(db_path),
        "THEMI_BACKUP_ENDPOINT": fake_s3.url,
        "THEMI_BACKUP_BUCKET": "themi-backups",
        "THEMI_BACKUP_ACCESS_KEY_ID": "TESTACCESSKEY",
        "THEMI_BACKUP_SECRET_ACCESS_KEY": "test/secret+key",
    }
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.chdir(tmp_path)  # no stray .env
    open_database(db_path).execute(
        "INSERT INTO family (id, name, timezone, created_at, updated_at) "
        "VALUES (1, 'Household', 'UTC', 'x', 'x')"
    )
    assert main(["backup"]) == 0
    assert "Backup saved themi/themi-" in capsys.readouterr().out
    assert main(["backup", "--list"]) == 0
    assert "1 snapshot(s); kept for 30 days." in capsys.readouterr().out

    with pytest.raises(SystemExit, match="Stop Themi"):
        main(["restore", "latest"])  # no --yes: refuses
    assert main(["restore", "latest", "--dry-run"]) == 0
    assert "Dry run: nothing was changed." in capsys.readouterr().out
    assert main(["restore", "latest", "--yes"]) == 0
    out = capsys.readouterr().out
    assert "Restored to" in out and "previous database is kept at" in out


# ----- TP10: backups to a folder -----------------------------------------------------------


@pytest.fixture
def drive(tmp_path: Path) -> Path:
    """A folder Themi was told to use, as with `themi backup --use-folder`."""
    folder = tmp_path / "drive"
    folder.mkdir()
    FolderClient(folder).use()
    return folder


def to_folder(family: SeededFamily, folder: Path) -> Backups:
    (place,) = places(BackupConfig(folder=folder), family.store.cipher)
    return place


async def test_a_folder_holds_backups_prunes_and_restores_them(
    family: SeededFamily, drive: Path, tmp_path: Path, frozen_clock: datetime
) -> None:
    kept = to_folder(family, drive)
    first = await kept.create(family.db)
    assert (drive / first.key).read_bytes().startswith(b"gAAAAA")  # encrypted, as in storage
    (drive / "holiday.jpg").write_bytes(b"theirs")
    clock.advance(timedelta(days=31))
    second = await kept.create(family.db)
    assert [s.key for s in await kept.prune()] == [first.key]
    names = sorted(p.name for p in drive.iterdir())
    assert names == [MARKER, "holiday.jpg", second.key]

    target = tmp_path / "restored" / "themi.db"
    await kept.restore("latest", target, dry_run=False)
    assert open_database(target).scalar("SELECT COUNT(*) FROM members") == 2


async def test_a_missing_drive_is_never_written_to_and_an_admin_hears(
    family: SeededFamily, drive: Path, tmp_path: Path, frozen_clock: datetime
) -> None:
    sent: list[tuple[str, str]] = []

    class Outbox:
        async def send(self, member, text, **kwargs):  # type: ignore[no-untyped-def]
            sent.append((text, kwargs["dedupe_key"]))

    kept = to_folder(family, drive)
    job = BackupJob(family.store, kept, Outbox())  # type: ignore[arg-type]
    assert (await job.run()).startswith("saved themi-")
    drive.rename(tmp_path / "unplugged")
    drive.mkdir()  # the empty folder the drive was mounted over

    for _ in range(3 * 24):
        clock.advance(timedelta(hours=1))
        await job.run()
    assert list(drive.iterdir()) == []
    assert "isn't there" in family.db.scalar("SELECT error FROM backup_runs ORDER BY id DESC")
    assert sent and all("may not be plugged in" in text for text, _ in sent)
    assert len({key for _, key in sent}) <= 2  # once a day
    with pytest.raises(FolderError, match="is the drive plugged in"):
        await kept.snapshots()  # not "no snapshots yet"

    drive.rmdir()
    (tmp_path / "unplugged").rename(drive)
    assert (await job.run()).startswith("saved")


async def test_a_full_drive_leaves_no_half_written_backup(
    family: SeededFamily, drive: Path, monkeypatch: pytest.MonkeyPatch, frozen_clock: datetime
) -> None:
    def full(_fd: int) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr("themi.backup.folder.os.fsync", full)
    kept = to_folder(family, drive)
    with pytest.raises(FolderError, match="is full"):
        await kept.create(family.db)
    assert [p.name for p in drive.iterdir()] == [MARKER]


async def test_a_file_half_written_when_the_power_went_is_tidied_later(
    family: SeededFamily, drive: Path, frozen_clock: datetime
) -> None:
    stamp = clock.now().astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    part = drive / f".themi-{stamp}.sqlite.gz.enc.part"
    part.write_bytes(b"half")
    clock.advance(timedelta(hours=1))
    kept = to_folder(family, drive)
    await kept.create(family.db)
    assert part.exists()  # another backup may still be writing it
    assert len(await kept.snapshots()) == 1  # and it isn't a backup
    clock.advance(timedelta(days=2))
    await kept.create(family.db)
    assert not part.exists()


async def test_storage_and_a_folder_fail_apart(
    family: SeededFamily, fake_s3: FakeS3, drive: Path, frozen_clock: datetime
) -> None:
    both = places(BackupConfig(fake_s3.config(), folder=drive), family.store.cipher)
    assert [p.place for p in both] == ["s3", "folder"]
    storage, folder = (BackupJob(family.store, p, None) for p in both)
    fake_s3.fail("put", 503)
    assert await storage.run() == "failed"
    assert (await folder.run()).startswith("saved")
    assert (await storage.run()).startswith("saved")  # the folder's doesn't count for it
    assert await folder.run() == "not due"


def test_the_cli_with_a_folder(
    fake_s3: FakeS3,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
    frozen_clock: datetime,
) -> None:
    db_path, folder = tmp_path / "data" / "themi.db", tmp_path / "drive"
    folder.mkdir()
    env = {
        "THEMI_SECRET_KEY": generate_key(),
        "THEMI_DB_PATH": str(db_path),
        "THEMI_BACKUP_DIR": str(folder),
    }
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.chdir(tmp_path)
    open_database(db_path).execute(
        "INSERT INTO family (id, name, timezone, created_at, updated_at) "
        "VALUES (1, 'Household', 'UTC', 'x', 'x')"
    )
    with pytest.raises(SystemExit, match="failed"):
        main(["backup"])  # not told to use it yet
    assert list(folder.iterdir()) == []
    assert main(["backup", "--use-folder"]) == 0
    assert "same disk as Themi's database" in capsys.readouterr().out
    assert main(["backup"]) == 0
    assert main(["backup", "--list"]) == 0
    assert f"1 snapshot(s) in {folder}; kept for 30 days." in capsys.readouterr().out

    # With storage too, `latest` is the newest of both, and one that's away is said.
    monkeypatch.setenv("THEMI_BACKUP_ENDPOINT", fake_s3.url)
    monkeypatch.setenv("THEMI_BACKUP_BUCKET", "themi-backups")
    monkeypatch.setenv("THEMI_BACKUP_ACCESS_KEY_ID", "TESTACCESSKEY")
    monkeypatch.setenv("THEMI_BACKUP_SECRET_ACCESS_KEY", "test/secret+key")
    clock.advance(timedelta(minutes=5))
    assert main(["backup"]) == 0
    assert len(fake_s3.objects) == 1 and len(list(folder.glob("themi-*"))) == 2
    fake_s3.fail("list", 503, times=100)
    assert main(["restore", "latest", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "Only looked in one place" in out and "Snapshot themi-" in out
