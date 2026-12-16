"""AR1c: which test files read which page files (the website's templates, stylesheets and
scripts), so `make test-changed` can run those when one changes.

testmon follows Python only. With testmon on, an audit hook notes each page file opened
while a test runs, and each test file's list is kept in `.test_reads/`, added to and never
trimmed: a list too long runs a test too many. `tools/changed_tests.py` reads them. A test
that starts Themi as another process has its reads missed; `make test-all` still runs it."""

from __future__ import annotations

import os
import sys
from collections import defaultdict
from typing import Any

import pytest

from tools.changed_tests import READS, ROOT, is_page_file

_PREFIX = f"{ROOT}{os.sep}"
_reads: defaultdict[str, set[str]] = defaultdict(set)  # by test file, both from the root
_running = ""  # the test file running now
_hooked = False


def _note(event: str, args: tuple[Any, ...]) -> None:
    if event != "open" or not _running or not isinstance(args[0], str):
        return
    path = args[0]
    if path.startswith(_PREFIX) and is_page_file(name := path[len(_PREFIX) :]):
        _reads[_running].add(name)


def pytest_configure(config: pytest.Config) -> None:
    global _hooked
    on = any(config.getoption(name, default=False) for name in ("testmon", "testmon_noselect"))
    if on and not _hooked:
        sys.addaudithook(_note)  # can't be taken off again; `_running` is what turns it on
        _hooked = True


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item: pytest.Item) -> Any:
    global _running
    _running = item.nodeid.split("::")[0] if _hooked else ""
    try:
        return (yield)
    finally:
        _running = ""


def pytest_sessionfinish() -> None:
    for test_file, read in _reads.items():
        kept = READS / f"{test_file.replace('/', '__')}.txt"
        before = set(kept.read_text().splitlines()) if kept.exists() else set()
        if not read <= before:
            kept.parent.mkdir(exist_ok=True)
            kept.write_text("\n".join(sorted(before | read)) + "\n")
