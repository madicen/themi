"""Fail if code outside the mail hub reads what only a mail service understands (IN3a).

A message's id at its service (`service_id`) and the labels it came with (`labels`) mean
something to that service alone, and an id may change when the message moves. Only the hub
(`themi.mail`) and the services read them. A feature names an email by its row in `emails` and
asks the hub for the rest: `link`, `in_main_inbox`, `archive`; or reads `in_inbox`, `unread`.

It reads each file's strings: `service_id` anywhere, and `labels` in one that has SQL on
`emails`.

Usage: python tools/check_mail.py [src root]   (defaults to src)
"""

from __future__ import annotations

import ast
import re
import sys
from collections.abc import Iterator
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# The hub, and each service.
MAY = ("themi/mail/", "themi_google/connectors/gmail/", "themi_microsoft/outlook_mail.py")

EMAILS = re.compile(r"\b(?:FROM|JOIN|UPDATE|INTO)\s+emails\b")
ID = re.compile(r"\bservice_id\b")
LABELS = re.compile(r"\blabels\b")


def strings(path: Path) -> Iterator[tuple[int, str]]:
    """Each string in a file but its docstrings: (line, text)."""
    tree = ast.parse(path.read_text(), filename=str(path))
    said = {
        id(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in said:
            yield node.lineno, node.value


def problems(src: Path) -> list[str]:
    out = []
    for path in sorted(src.rglob("*.py")):
        rel = path.relative_to(src).as_posix()
        if rel.startswith(MAY):
            continue
        found = list(strings(path))
        reads_mail = any(EMAILS.search(text) for _, text in found)
        for line, text in found:
            if ID.search(text):
                out.append(f"{rel}:{line}: reads an email's service_id; ask the mail hub instead")
            elif reads_mail and LABELS.search(text) and (text == "labels" or EMAILS.search(text)):
                out.append(f"{rel}:{line}: reads an email's labels; ask the mail hub instead")
    return out


def main(argv: list[str]) -> int:
    found = problems(Path(argv[1]) if len(argv) > 1 else REPO_ROOT / "src")
    for line in found:
        print(line)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
