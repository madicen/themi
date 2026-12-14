"""MG1-MG6 (Account Migration Plan): moving a member's account to another Themi. The
scenario's Themi is one side; `other_themi` makes the other, in memory."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import httpx
import pytest

from tests.fixtures.web import flash, sign_in, site
from tests.scenarios.harness import Scenario
from themi import clock
from themi.accounts import SYSTEM, Member, Role
from themi.accounts.store import AccountStore
from themi.core import keys
from themi.migration import crypto
from themi.migration.module import NAME, AccountMigrationModule
from themi.migration.pairing import PATH, NotPaired, Pairing, PairingError
from themi.storage import migrations
from themi.storage.db import Database
from themi.storage.secrets import Cipher, generate_key

__all__ = ["site"]


@dataclass
class Other:
    """The other Themi: its pairing, its store and its admin."""

    pairing: Pairing
    store: AccountStore
    admin: Member


def other_themi(name: str = "Allie's Themi") -> Other:
    db = Database(":memory:")
    migrations.apply(db)
    assert AccountMigrationModule.migrations is not None
    migrations.apply_track(db, NAME, AccountMigrationModule.migrations)
    cipher = Cipher(generate_key())
    store = AccountStore(db, cipher)
    store.create_family("Allie's place", "America/Los_Angeles")
    admin = store.create_member(SYSTEM, "Allie", Role.ADMIN)
    return Other(Pairing(db, cipher, name, "https://allie.example"), store, admin)


def ours(scenario: Scenario) -> Pairing:
    return scenario.app.services.get(keys.pairing)


def through(client: httpx.AsyncClient):
    """The other Themi's send, to the scenario's pairing address over its website."""

    async def send(url: str, body: dict[str, Any]) -> dict[str, Any]:
        response = await client.post(PATH, json=body)
        if response.status_code != 200:
            raise PairingError(response.json()["error"])
        return response.json()

    return send


async def test_a_code_pairs_once_and_both_keep_the_other(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin = scenario.member("Erin")
    code = ours(scenario).new_code(erin)
    other = other_themi()
    peer = await other.pairing.pair(other.admin, "https://themi.test", code, through(site))
    assert peer.sign_public == ours(scenario).identity().sign_public
    assert other.pairing.peers() == [peer]
    (theirs,) = ours(scenario).peers()
    assert theirs.name == "Allie's Themi"
    assert theirs.sign_public == other.pairing.identity().sign_public
    late = other_themi("Someone else")
    with pytest.raises(PairingError, match="isn't right"):
        await late.pairing.pair(late.admin, "https://themi.test", code, through(site))


async def test_a_code_runs_out(scenario: Scenario, site: httpx.AsyncClient) -> None:
    code = ours(scenario).new_code(scenario.member("Erin"))
    clock.advance(timedelta(minutes=16))
    other = other_themi()
    with pytest.raises(PairingError, match="run out"):
        await other.pairing.pair(other.admin, "https://x", code, through(site))
    assert ours(scenario).peers() == []


async def test_five_wrong_codes_void_the_one_showing(scenario: Scenario) -> None:
    code = ours(scenario).new_code(scenario.member("Erin"))
    other = other_themi().pairing
    for _ in range(5):
        with pytest.raises(PairingError):
            ours(scenario).accept(other._offer("AAAA-BBBB-CCCC"))
    with pytest.raises(PairingError):
        ours(scenario).accept(other._offer(code))


async def test_an_offer_not_signed_by_its_key_is_refused(scenario: Scenario) -> None:
    code = ours(scenario).new_code(scenario.member("Erin"))
    offer = other_themi().pairing._offer(code)
    offer["box_public"] = other_themi("Mallory").pairing._offer(code)["box_public"]
    with pytest.raises(PairingError, match="isn't signed"):
        ours(scenario).accept(offer)
    assert ours(scenario).peers() == []


async def test_the_private_keys_are_kept_encrypted(scenario: Scenario) -> None:
    me = ours(scenario).identity()
    row = scenario.app.db.one("SELECT * FROM migration_identity")
    assert row is not None
    assert me.sign_private not in bytes(row["sign_private"])
    assert me.box_private not in bytes(row["box_private"])
    assert ours(scenario).identity() == me  # made once
    signed = crypto.sign(me.sign_private, b"hello")
    crypto.verify(me.sign_public, b"hello", signed)


async def test_an_unpaired_themi_is_refused_and_removing_unpairs(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    other = other_themi()
    key = other.pairing.identity().sign_public
    with pytest.raises(NotPaired):
        ours(scenario).peer(key)
    code = ours(scenario).new_code(scenario.member("Erin"))
    await other.pairing.pair(other.admin, "https://themi.test", code, through(site))
    (peer,) = ours(scenario).peers()
    assert ours(scenario).peer(key) == peer
    with pytest.raises(PermissionError):
        ours(scenario).remove(scenario.member("Husband"), peer.id)
    ours(scenario).remove(scenario.member("Erin"), peer.id)
    with pytest.raises(NotPaired):
        ours(scenario).peer(key)


async def test_the_page_is_for_admins(scenario: Scenario, site: httpx.AsyncClient) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    shown = await site.post("/migration", data={"csrf": csrf, "action": "code"})
    assert shown.status_code == 303 and "code=" in shown.headers["location"]
    page = (await site.get(shown.headers["location"])).text
    assert "It works once, for 15" in page
    assert "None yet." in await flash(site, "/migration")
    await site.post("/logout", data={"csrf": csrf})
    site.cookies.clear()
    await sign_in(scenario, site, "Husband")
    refused = await site.get("/migration")
    assert refused.status_code in (303, 403)
