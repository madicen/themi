"""AP3: the Themi app's own file, which a release puts in the image (docs/DEVELOPMENT.md).

`THEMI_APP_FILE` names it; its version is in a file beside it. Themi run from the repo, or a
release built with no signing key, has neither, and then there's nothing to install or update."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

APK = "application/vnd.android.package-archive"
VERSION = re.compile(r"\d{1,3}\.\d{1,3}\.\d{1,3}")


@dataclass(frozen=True)
class AppFile:
    path: Path
    version: str


def app_file() -> AppFile | None:
    named = os.environ.get("THEMI_APP_FILE", "").strip()
    if not named:
        return None
    path = Path(named)
    try:
        version = path.with_name(path.name + ".version").read_text().strip()
    except OSError:
        return None
    return AppFile(path, version) if path.is_file() and VERSION.fullmatch(version) else None


def older(version: str | None, than: str) -> bool:
    """Is a frame's app older than the one here? Not when its version isn't known."""
    if version is None or not VERSION.fullmatch(version):
        return False
    return _numbers(version) < _numbers(than)


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in version.split("."))
