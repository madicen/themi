"""AR1c: what `make test-changed` runs for a changed file that isn't Python."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests.fixtures import page_reads
from tools.changed_tests import ROOT, changed_files, golden_tests, pick, readers

CSS = "src/themi_home/web/static/wall.css"
PAGE = "src/themi/web/templates/tasks.html"
READ_BY = {CSS: {"tests/a.py", "tests/b.py"}, PAGE: {"tests/b.py", "tests/c.py"}}
GOLDEN = {"tests/scenarios/test_golden.py"}


def test_nothing_changed_runs_nothing_more() -> None:
    assert pick([], READ_BY, GOLDEN) == (set(), "")


def test_a_changed_page_file_runs_the_tests_that_read_it() -> None:
    assert pick([CSS], READ_BY, GOLDEN) == ({"tests/a.py", "tests/b.py"}, "")
    both = {"tests/a.py", "tests/b.py", "tests/c.py"}
    assert pick([CSS, PAGE], READ_BY, GOLDEN) == (both, "")


def test_a_golden_file_runs_the_tests_that_compare_with_it() -> None:
    assert pick(["tests/golden/tools.json"], READ_BY, GOLDEN) == (GOLDEN, "")
    assert "tests/scenarios/test_golden.py" in golden_tests()


@pytest.mark.parametrize(
    "name",
    [
        "src/themi/storage/schema/0219_new.sql",
        "pyproject.toml",
        "src/themi_home/setup/pantry.md",
        "src/themi_home/drawing_templates/chart.svg",  # read once per process
        "src/themi/web/templates/new_page.html",  # no test seen reading it
    ],
)
def test_anything_else_runs_everything(name: str) -> None:
    assert pick([CSS, name], READ_BY, GOLDEN) == (set(), name)


def test_only_files_newer_than_the_last_run_count(tmp_path: Path) -> None:
    for name in (
        "pyproject.toml",
        "src/old.css",
        "src/new.css",
        "src/new.py",
        "tests/x",
        "tools/y",
    ):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("")
        os.utime(tmp_path / name, (100, 100))
    (tmp_path / ".testmondata").write_text("")
    os.utime(tmp_path / ".testmondata", (200, 200))
    assert changed_files(tmp_path) == []
    for name in ("src/new.css", "src/new.py"):
        os.utime(tmp_path / name, (300, 300))
    assert changed_files(tmp_path) == ["src/new.css"]


def test_what_a_test_file_read_is_kept_and_added_to(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(page_reads, "READS", tmp_path / "reads")
    reads: dict[str, set[str]] = {}
    monkeypatch.setattr(page_reads, "_reads", reads)

    def note(name: str) -> None:
        reads.setdefault(page_reads._running, set())
        page_reads._note("open", (str(ROOT / name), "r", 0))

    monkeypatch.setattr(page_reads, "_running", "tests/unit/test_one.py")
    note(CSS)
    note("src/themi/storage/schema/0001_x.sql")  # not a page file
    page_reads.pytest_sessionfinish()
    reads.clear()
    note(PAGE)  # a later run, of one of its tests
    page_reads.pytest_sessionfinish()
    one = {"tests/unit/test_one.py"}
    assert readers(tmp_path / "reads") == {CSS: one, PAGE: one}
