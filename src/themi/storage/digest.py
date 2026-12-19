"""A short mark of some rows, to tell whether they've changed since it was last asked for."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from typing import Any


def digest(rows: Sequence[Any]) -> str:
    """The same for the same rows, whenever Themi was started."""
    text = json.dumps(rows, default=str)
    return hashlib.blake2b(text.encode(), digest_size=8).hexdigest()
