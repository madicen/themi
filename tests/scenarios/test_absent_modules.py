"""AR1a: a Themi without some modules has none of their tables, and nothing may read them.

Every other test's database has every module's tables (tests/fixtures/db.py), so code that
reads a module's table without asking whether the module is there would pass them all. Here
the database starts with the core's tables alone and gets only the loaded modules' own, as
on a real Themi; then every periodic job runs and every page without a parameter opens."""

from __future__ import annotations

import logging

import httpx
import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import family_modules
from tests.fixtures.db import core_db
from tests.fixtures.family import SeededFamily, seed_family
from tests.fixtures.web import sign_in, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_golden import routes_of
from themi.accounts import AccountStore
from themi.config import available_modules
from themi.modules import Module
from themi.storage.secrets import Cipher, generate_key

LEAVES = ("/signed-out", "/modules/restart")  # signs out, or waits for a restart


@pytest.fixture
def store() -> AccountStore:
    """The `family` fixture's store, on a database with the core's tables only."""
    return AccountStore(core_db(), Cipher(generate_key()))


def no_features() -> list[Module]:
    return [m for m in family_modules() if m.name in ("telegram", "gemini")]


def standard_only() -> list[Module]:
    return [m for m in family_modules() if type(m).__module__.startswith("themi.")]


@pytest.mark.parametrize("chosen", [no_features, standard_only, family_modules])
async def test_nothing_reads_the_tables_of_a_module_thats_off(
    family: SeededFamily, fake_telegram: FakeTelegram, caplog: pytest.LogCaptureFixture, chosen
) -> None:
    scenario = Scenario(family, fake_telegram, modules=chosen())
    db = scenario.app.db
    on = {m.name for m in scenario.app.modules}
    have = {r["name"] for r in db.query("SELECT name FROM sqlite_master WHERE type = 'table'")}
    absent = {
        table
        for name, cls in available_modules().items()
        if name not in on
        for table in cls.ownership
    }
    assert absent and not absent & have  # the point of this test

    with caplog.at_level(logging.WARNING):
        for job in scenario.app.periodic:
            await job.run()  # what a missing table raises fails the test
        async with web_client(scenario) as site:
            await sign_in(scenario, site, "Erin")
            opened = 0
            for method, path in (route.split(" ", 1) for route in routes_of(scenario)):
                if method != "GET" or "{" in path or path in LEAVES:
                    continue
                answer: httpx.Response = await site.get(path)
                assert answer.status_code < 500, f"{path}: {answer.status_code}"
                opened += 1
            assert opened >= 10
    assert "no such table" not in caplog.text


def test_the_fixture_families_have_every_table() -> None:
    """The speed this is the price of: the ordinary fixture has the tables already, so an
    app a test builds applies no migrations."""
    from tests.fixtures.family import make_store
    from themi.storage.migrations import apply_track

    db = seed_family(make_store()).db
    for name, cls in available_modules().items():
        if cls.migrations is not None:
            assert apply_track(db, name, cls.migrations) == [], name
