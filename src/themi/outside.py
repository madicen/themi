"""TP1: what Themi contacts outside the home, beyond its modules.

A module says what it contacts itself (`Module.outside`). What the core contacts, with any
modules on or none, is listed here. Private (TP2, TP3) goes by both lists.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from themi.modules.base import Module


def keeps_off(cls: type[Module]) -> bool:
    """TP2: whether Private keeps this module off for what it contacts itself. One that goes
    outside for only a part of what it does stays on, and one whose address decides."""
    return cls.outside is not None and cls.outside.when == "always"


def why_off(cls: type[Module]) -> str:
    return f"it contacts {cls.outside.who}" if cls.outside is not None else ""


@dataclass(frozen=True)
class CorePart:
    name: str  # "Backups"
    who: str  # what it contacts, in words
    files: tuple[str, ...]  # the code that does, under src/ (a folder ends with "/")


CORE = (
    CorePart("Backups", "the S3-compatible storage they're set to go to", ("themi/backup/s3.py",)),
    CorePart(
        "Moving accounts",
        "the other Themi",
        (
            "themi/migration/pairing.py",
            "themi/migration/cancel.py",
            "themi/migration/family_link.py",
        ),
    ),
    # `themi init` checks the bot token it's given
    CorePart("The command line's setup", "Telegram, to check a bot token", ("themi/cli.py",)),
)
