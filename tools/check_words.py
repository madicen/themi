"""Words that fit only one family, in any text of the program (strings, templates, setup notes).

- HH7: "either of you" is said only by `themi.accounts.together`, which counts who lives here.
- HH9: our own names, pets and employers. An example uses the made-up cast (Dana, Eli, Robin;
  the children Wren and Theo; the pets Biscuit, Olive and Pepper), of mixed pronouns.

Comments and docstrings may say them. `words-ok` on the line lets one be, with why: words a
person says that Themi listens for, or a place that is about exactly two.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TWO = re.compile(
    r"\b(?:either|both) of (?:you|them)\b|\byou both\b|\byou two\b|\bthe two of you\b"
    r"|\bon both (?:your |partners' )?lists\b",
    re.IGNORECASE,
)
OURS = re.compile(
    r"\b(?:Erin|Michael|Madicen|Merlin|Juneau|Lysa|Allie|Mimi|StackAdapt|Hundo|Prius)\b"
)
SAID_THERE = "src/themi/accounts/together.py"
OK = "words-ok"


def _found(text: str) -> str | None:
    said = TWO.search(text) or OURS.search(text)
    return said[0] if said else None


def _docstrings(tree: ast.AST) -> set[int]:
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            found.add(id(node.value))
    return found


def in_python(text: str) -> list[tuple[int, str]]:
    """(line, words) for each two-person wording in a string that isn't a docstring."""
    tree = ast.parse(text)
    lines, skip, found = text.splitlines(), _docstrings(tree), []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
            continue
        if id(node) in skip:
            continue
        spans = lines[node.lineno - 1 : node.end_lineno]
        if (said := _found(node.value)) and not any(OK in line for line in spans):
            found.append((node.lineno, said))
    return found


def in_page(text: str) -> list[tuple[int, str]]:
    text = re.sub(r"\{#.*?#\}", lambda m: "\n" * m[0].count("\n"), text, flags=re.DOTALL)
    return [
        (n, said)
        for n, line in enumerate(text.splitlines(), 1)
        if (said := _found(line)) and OK not in line
    ]


def in_template(text: str) -> list[tuple[int, str]]:
    """A household template (toml) or a script: what's after a comment mark isn't read."""
    return in_page(
        "\n".join(re.split(r"^\s*(?:#|//)|\s(?:#|//) ", x)[0] for x in text.splitlines())
    )


LOOKS = {
    ".py": in_python,
    ".html": in_page,
    ".md": in_page,
    ".js": in_template,
    ".toml": in_template,
}


def main() -> int:
    problems = []
    for path in sorted((ROOT / "src").rglob("*")):
        name = str(path.relative_to(ROOT))
        if name == SAID_THERE or path.suffix not in LOOKS:
            continue
        text = path.read_text(encoding="utf-8")
        problems += [f"{name}:{line}: '{said}'" for line, said in LOOKS[path.suffix](text)]
    for problem in problems:
        print(f"{problem}: fits only one family (see tools/check_words.py)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
