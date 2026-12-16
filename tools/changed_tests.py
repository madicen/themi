"""What `make test-changed` runs for a changed file that isn't Python (AR1c).

testmon picks the tests a Python change touches. For the other files changed since the last
run (newer than `.testmondata`), this prints one of:

- nothing: no such file changed, testmon's pick is enough;
- test files: the ones that read the changed pages (`.test_reads/`, kept by
  tests/fixtures/page_reads.py) or compare with golden files;
- `all`: something else changed (a migration, a module's guide, pyproject.toml), a page file
  no test has been seen reading, or there's no record yet.

It says why on stderr. Usage: python tools/changed_tests.py
"""

from __future__ import annotations

import sys
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
READS = ROOT / ".test_reads"
DATA = ROOT / ".testmondata"
GOLDEN = "tests/golden/"
ALL = "all"


def is_page_file(name: str) -> bool:
    """A website template or static file, by its path from the repo's root. The drawings'
    templates aren't: they're read once per process, so only one test is seen reading them."""
    return name.startswith("src/") and ("/web/templates/" in name or "/web/static/" in name)


def changed_files(root: Path = ROOT) -> list[str]:
    """The files that aren't Python, changed since testmon's last run."""
    since = (root / ".testmondata").stat().st_mtime
    found = [root / "pyproject.toml"]
    for top in ("src", "tests", "tools"):
        found += (root / top).rglob("*")
    return sorted(
        path.relative_to(root).as_posix()
        for path in found
        if path.suffix not in (".py", ".pyc")
        and ".egg-info" not in path.as_posix()
        and path.is_file()
        and path.stat().st_mtime > since
    )


def readers(reads: Path = READS) -> dict[str, set[str]]:
    """Each page file's test files."""
    out: dict[str, set[str]] = {}
    for kept in reads.glob("*.txt"):
        test_file = kept.stem.replace("__", "/")
        for name in kept.read_text().splitlines():
            out.setdefault(name, set()).add(test_file)
    return out


def golden_tests(root: Path = ROOT) -> set[str]:
    """The tests that compare with a golden file: the ones that mention them."""
    return {
        path.relative_to(root).as_posix()
        for path in (root / "tests").rglob("test_*.py")
        if "golden" in path.read_text()
    }


def pick(
    changed: Iterable[str], read_by: dict[str, set[str]], golden: set[str]
) -> tuple[set[str], str]:
    """(the test files to run, the changed file that means every test must run, or "")."""
    picked: set[str] = set()
    for name in changed:
        if name.startswith(GOLDEN):
            picked |= golden
        elif is_page_file(name) and read_by.get(name):
            picked |= read_by[name]
        else:
            return set(), name
    return picked, ""


def main() -> int:
    if not DATA.exists() or not READS.is_dir():
        print("No record of a run yet: running every test.", file=sys.stderr)
        print(ALL)
        return 0
    changed = changed_files()
    picked, everything = pick(changed, readers(), golden_tests())
    if everything:
        print(f"{everything} changed (and maybe more): running every test.", file=sys.stderr)
        print(ALL)
        return 0
    there = sorted(test for test in picked if (ROOT / test).exists())
    if there:
        print(f"{', '.join(changed)} changed: {len(there)} test files read it.", file=sys.stderr)
        print(" ".join(there))
    return 0


if __name__ == "__main__":
    sys.exit(main())
