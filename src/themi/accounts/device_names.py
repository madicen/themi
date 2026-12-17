"""F101j (bug #355): what a device is called at home. The maker's app can name one with its
serial number at the end ("Whoosh - SFU8011679h"); the family knows it as "Whoosh".

Only a serial the maker's own data gives (the device's id there) is taken off, never a number
that's part of the name ("Feeder 2"), and not when two devices would then share a name.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable

SERIAL = re.compile(r"^(?P<name>.*\w.*?)[\s\-\u2013\u2014:#(]+(?P<serial>[A-Za-z0-9]{5,})\)?$")
EXTRA = 2  # letters a label adds to the id the maker's data gives ("SFU8011679h")


def without_serial(name: str, external_id: str) -> str:
    match = SERIAL.match(name.strip())
    if match is None or len(external_id) < 5:
        return name
    said, known = match["serial"].casefold(), external_id.casefold()
    if not said.startswith(known) or len(said) - len(known) > EXTRA:
        return name
    return match["name"].strip()


def household_names(devices: Iterable[tuple[int, str, str]]) -> dict[int, str]:
    """What each device is called, from (id, the maker's name, the maker's id)."""
    given = list(devices)
    short = {n: without_serial(name, external) for n, name, external in given}
    shared = Counter(name.casefold() for name in short.values())
    return {n: short[n] if shared[short[n].casefold()] == 1 else name for n, name, _ in given}


__all__ = ["household_names", "without_serial"]
