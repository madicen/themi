"""A seeded family for tests: Erin (admin) and her husband (member).

Use the `family` fixture in any test that needs people; it builds a fresh
in-memory database each time. `seed_family()` does the same for code that
manages its own store (scenario harnesses, scripts).

The husband's real name is set during setup, so the fixture just calls him
"Husband".
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from tests.fixtures.db import core_db, migrated_db
from themi.accounts import SYSTEM, AccountStore, Family, Member, Role
from themi.accounts.region import start_in
from themi.accounts.ties import HEARS
from themi.storage.db import Database
from themi.storage.secrets import Cipher, generate_key
from themi_home.pantry import PantrySettings
from themi_home.spending import SpendingSettings

ERIN_TELEGRAM_ID = 1001
HUSBAND_TELEGRAM_ID = 1002


@dataclass(frozen=True)
class SeededFamily:
    store: AccountStore
    family: Family
    erin: Member
    husband: Member

    @property
    def db(self) -> Database:
        return self.store.db

    def refresh(self) -> SeededFamily:
        """Re-read both members after a test changed them."""
        return SeededFamily(
            self.store,
            self.store.get_family() or self.family,
            self.store.get_member(self.erin.id),
            self.store.get_member(self.husband.id),
        )


def seed_family(store: AccountStore) -> SeededFamily:
    family = store.create_family("Household", "America/Los_Angeles")
    start_in(store, "US")  # HH12
    store.save_household(SYSTEM, SpendingSettings, takeout_budget_cents=200_00)  # CR7c
    store.save_household(
        SYSTEM, PantrySettings, staples=("olive oil", "eggs", "rice", "coffee", "cat food")
    )
    erin = store.create_member(SYSTEM, "Erin", Role.ADMIN)
    husband = store.create_member(SYSTEM, "Husband", Role.MEMBER)
    store.update_settings(
        SYSTEM,
        erin.id,
        quiet_start="21:30",
        quiet_end="08:00",
        daily_limit=6,
        pda_strength=2,
        recovery_hours=8,
    )
    store.update_settings(
        SYSTEM,
        husband.id,
        quiet_start="23:00",
        quiet_end="07:00",
        daily_limit=8,
        pda_strength=1,
        recovery_hours=4,
    )
    # The plan's defaults: text tasks to Erin, calls to her husband.
    store.update_family(SYSTEM, task_owners={"text": erin.id, "call": husband.id})
    be_partners(store, erin, husband)
    store.redeem_invite(store.create_invite(SYSTEM, erin.id), ERIN_TELEGRAM_ID)
    store.redeem_invite(store.create_invite(SYSTEM, husband.id), HUSBAND_TELEGRAM_ID)
    return SeededFamily(
        store, store.get_family() or family, store.get_member(erin.id), store.get_member(husband.id)
    )


def be_partners(store: AccountStore, *people: Member) -> None:
    """HH3: each says the others are partners, and may be told everything."""
    for one in people:
        for other in people:
            if one.id != other.id:
                store.ties.ask(one, other.id)
                store.ties.tell(one, other.id, HEARS)


def adults(store: AccountStore) -> list[int]:
    """Every adult here, for a child whose guardians they all are (HH5)."""
    return [m.id for m in store.list_members() if not m.is_child]


def make_store() -> AccountStore:
    return AccountStore(migrated_db(), Cipher(generate_key()))


def make_core_store() -> AccountStore:
    """One with the core's tables only, for tests of what a module's own track brings."""
    return AccountStore(core_db(), Cipher(generate_key()))


@pytest.fixture
def store() -> AccountStore:
    """An empty, migrated store with no family yet."""
    return make_store()


@pytest.fixture
def family(store: AccountStore) -> SeededFamily:
    return seed_family(store)


def guardian_boxes(store: AccountStore) -> dict[str, str]:
    """The Family page's ticks for a new child, every adult here a guardian (HH5)."""
    return {f"guardian_{i}": "on" for i in adults(store)}
