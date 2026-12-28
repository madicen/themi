"""TP10: snapshots in a folder: a USB drive or a network share, mounted where Themi runs.

The same few calls as the S3 client. A drive that isn't plugged in leaves an empty folder
where it would be, on Themi's own disk, so a folder is written to only when it holds MARKER,
which `themi backup --use-folder` puts there once, by hand, with the drive in place.
"""

from __future__ import annotations

import asyncio
import errno
import logging
import os
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

from themi import clock
from themi.backup.s3 import S3Object

log = logging.getLogger(__name__)

MARKER = ".themi-backups"
MARKER_TEXT = "Themi keeps its backups in this folder. It won't write here without this file.\n"
PART = ".part"
PART_NAME = re.compile(r"^\.themi-(\d{8}T\d{6}Z)\..*\.part$")
NOT_THERE_TEXT = (
    "the backup folder {folder} isn't there: is the drive plugged in and mounted? "
    "(For a new folder, run `themi backup --use-folder` once.)"
)


class FolderError(Exception):
    """What's wrong with the backup folder, in plain words."""


class FolderClient:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    async def ready(self) -> None:
        await asyncio.to_thread(self._check)

    async def put(self, key: str, data: bytes) -> None:
        await asyncio.to_thread(self._put, key, data)

    async def get(self, key: str) -> bytes:
        try:
            return await asyncio.to_thread((self.folder / key).read_bytes)
        except OSError as exc:
            raise self._plain(exc) from exc

    async def delete(self, key: str) -> None:
        try:
            await asyncio.to_thread((self.folder / key).unlink, missing_ok=True)
        except OSError as exc:
            raise self._plain(exc) from exc

    async def list(self, prefix: str) -> list[S3Object]:
        return await asyncio.to_thread(self._list, prefix)

    def use(self) -> None:
        """Mark the folder as the one for backups, once it's shown it can be written to."""
        if not self.folder.is_dir():
            raise FolderError(
                f"there's no folder {self.folder}: plug the drive in, or make it first"
            )
        try:
            (self.folder / MARKER).write_text(MARKER_TEXT)
        except OSError as exc:
            raise self._plain(exc) from exc

    def same_disk_as(self, path: Path) -> bool:
        """Whether the folder is on the same disk as `path` (or its nearest folder)."""
        while not path.exists() and path != path.parent:
            path = path.parent
        return self.folder.stat().st_dev == path.stat().st_dev

    def _marked(self) -> bool:
        try:
            return (self.folder / MARKER).is_file()
        except OSError:
            return False

    def _check(self) -> None:
        if not self._marked():
            raise FolderError(NOT_THERE_TEXT.format(folder=self.folder))

    def _put(self, key: str, data: bytes) -> None:
        self._check()
        self._sweep()
        target = self.folder / key
        part = self.folder / f".{key}{PART}"
        try:
            with part.open("wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            part.replace(target)
        except OSError as exc:
            try:
                part.unlink(missing_ok=True)
            except OSError:
                log.warning("Couldn't remove %s", part)
            raise self._plain(exc) from exc
        self._settle()

    def _settle(self) -> None:
        """The new name on the disk too, where the folder's file system can."""
        try:
            at = os.open(self.folder, os.O_RDONLY)
        except OSError:
            return
        try:
            os.fsync(at)
        except OSError:  # some network shares can't
            pass
        finally:
            os.close(at)

    def _sweep(self) -> None:
        """Half-written files left when the power went, over a day old."""
        cutoff = clock.now() - timedelta(days=1)
        try:
            for path in self.folder.iterdir():
                found = PART_NAME.match(path.name)
                if found is None:
                    continue
                begun = datetime.strptime(found.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
                if begun < cutoff:
                    path.unlink(missing_ok=True)
        except OSError as exc:
            log.warning("Couldn't tidy the backup folder: %s", exc)

    def _list(self, prefix: str) -> list[S3Object]:
        found = []
        try:
            for path in self.folder.iterdir():
                if not path.name.startswith(prefix) or path.name.startswith("."):
                    continue
                if path.is_file():
                    stat = path.stat()
                    changed = datetime.fromtimestamp(stat.st_mtime, UTC)
                    found.append(S3Object(path.name, stat.st_size, changed))
        except OSError as exc:
            raise self._plain(exc) from exc
        if not found:  # an empty folder may be where the drive goes, so it isn't "none yet"
            self._check()
        return found

    def _plain(self, exc: OSError) -> FolderError:
        if exc.errno in (errno.ENOSPC, errno.EDQUOT):
            return FolderError(f"the backup folder {self.folder} is full")
        if exc.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
            return FolderError(f"Themi isn't allowed to write in the backup folder {self.folder}")
        if exc.errno == errno.ENOENT and not self.folder.is_dir():
            return FolderError(NOT_THERE_TEXT.format(folder=self.folder))
        return FolderError(f"the backup folder {self.folder} can't be used ({exc.strerror})")
