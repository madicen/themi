"""MP14: every picture the README, the guides and the modules' setup pages name is there, and
every picture in docs/images is named somewhere."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAGES = [
    ROOT / "README.md",
    *sorted((ROOT / "docs").rglob("*.md")),
    *sorted((ROOT / "src").rglob("setup/*.md")),
]
NAMED = re.compile(r"""!\[[^\]]*\]\(([^)\s]+)\)|(?:src|srcset)="([^"\s]+)\"""")


def pictures(page: Path) -> list[Path]:
    found = [a or b for a, b in NAMED.findall(page.read_text(encoding="utf-8"))]
    return [(page.parent / name).resolve() for name in found if "://" not in name]


def test_every_picture_named_is_there() -> None:
    missing = [
        f"{page.relative_to(ROOT)}: {picture.name}"
        for page in PAGES
        for picture in pictures(page)
        if not picture.is_file()
    ]
    assert missing == []


def test_every_picture_there_is_used() -> None:
    used = {picture for page in PAGES for picture in pictures(page)}
    assert sorted(p.name for p in (ROOT / "docs" / "images").iterdir() if p not in used) == []
