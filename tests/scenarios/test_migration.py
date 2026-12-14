"""MG1-MG6 (Account Migration Plan): moving a member's account to another Themi. The
scenario's Themi is one side; `other_themi` makes the other, in memory."""

from __future__ import annotations

import base64
import json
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
from themi.migration.bundle import BundleError, open_bundle
from themi.migration.module import NAME, AccountMigrationModule
from themi.migration.moves import Moves
from themi.migration.pairing import PATH, NotPaired, Pairing, PairingError
from themi.storage import migrations
from themi.storage.db import Database
from themi.storage.secrets import Cipher, Secret, generate_key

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


# ----- MG3: export, the dry run and the bundle ---------------------------------------------


async def paired_with(scenario: Scenario, other: Other) -> int:
    """The scenario's Themi paired with `other`; returns the peer's id here."""
    code = other.pairing.new_code(other.admin)

    async def send(url: str, body: dict[str, Any]) -> dict[str, Any]:
        return other.pairing.accept(body)

    peer = await ours(scenario).pair(scenario.member("Erin"), "https://allie.example", code, send)
    return peer.id


SECRET_TOKEN = "1//refresh-token-never-travels"
SECRET_KEY = "sk-ant-never-travels"


async def erins_things(scenario: Scenario) -> None:
    """Erin's own things, the household's, and her secrets."""
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    board = scenario.app.services.get(keys.taskboard)
    await board.create(husband, "Renew Erin's passport", "errand", 2, assignee=erin)
    gutters = await board.create(erin, "Clean the gutters", "physical", 2)
    db, now = scenario.app.db, "2028-01-01T00:00:00+00:00"
    db.execute("UPDATE tasks SET assignee = NULL, shared = 1 WHERE id = ?", (gutters.id,))
    mine = db.execute(
        "INSERT INTO lists (name, owner_id, created_by, created_at) VALUES (?, ?, ?, ?)",
        ("Erin's books to read", erin.id, erin.id, now),
    )
    db.execute(
        "INSERT INTO list_items (list_id, name, added_by, added_at) VALUES (?, ?, ?, ?)",
        (mine, "Piranesi", erin.id, now),
    )
    shared = db.execute(
        "INSERT INTO lists (name, owner_id, created_by, created_at) VALUES (?, NULL, ?, ?)",
        ("Costco run", erin.id, now),
    )
    db.execute(
        "INSERT INTO list_items (list_id, name, added_by, added_at) VALUES (?, ?, ?, ?)",
        (shared, "Paper towels", erin.id, now),
    )
    db.execute(
        "INSERT INTO message_log (member_id, direction, text, kind, created_at) "
        "VALUES (?, 'in', 'remind me about the dentist', 'text', ?)",
        (erin.id, now),
    )
    db.execute(
        "INSERT INTO energy_signals (member_id, source, value, note, created_at) "
        "VALUES (?, 'day_level', 0.5, '', ?)",
        (erin.id, now),
    )
    scenario.app.store.add_linked_account(
        SYSTEM, erin.id, "gmail", "erin@example.com", Secret(SECRET_TOKEN)
    )
    db.execute(
        "INSERT INTO ai_backends (member_id, label, kind, model, api_key, created_at, "
        "updated_at) VALUES (?, 'mine', 'anthropic', 'x', ?, ?, ?)",
        (erin.id, scenario.app.store.cipher.encrypt(SECRET_KEY), now, now),
    )


def moves(scenario: Scenario) -> Moves:
    return scenario.app.services.get(keys.moves)


async def test_the_dry_run_counts_what_goes_and_what_stays(scenario: Scenario) -> None:
    await erins_things(scenario)
    report = moves(scenario).dry_run(scenario.member("Erin"), set())
    goes = {c.name: c for c in report.goes}
    account = goes["account"]
    assert account.tables["tasks"] == 1  # her passport, not the household's gutters
    assert account.tables["lists"] == 1 and account.tables["list_items"] == 1
    assert account.tables["members"] == 1
    assert {c.name for c in report.left_out} == {"history", "energy"}
    assert any("link them again" in line for line in report.stays)
    chosen = moves(scenario).dry_run(scenario.member("Erin"), {"history", "energy"})
    assert {c.name for c in chosen.goes} >= {"account", "history", "energy"}
    assert chosen.left_out == []


async def test_the_bundle_is_sealed_signed_and_holds_no_secret(scenario: Scenario) -> None:
    await erins_things(scenario)
    other = other_themi()
    peer_id = await paired_with(scenario, other)
    erin = scenario.member("Erin")
    data = moves(scenario).bundle(erin, peer_id, {"history", "energy"})
    assert b"passport" not in data and b"Piranesi" not in data  # encrypted
    sender = other.pairing.peer(ours(scenario).identity().sign_public)
    contents = open_bundle(data, other.pairing.identity(), sender)
    inner = json.dumps(contents.files) + json.dumps(contents.manifest)
    assert "passport" in inner and "Piranesi" in inner
    for secret in (SECRET_TOKEN, SECRET_KEY, "erin@example.com"):
        assert secret not in inner
    assert "linked_accounts" not in inner and "ai_backends" not in inner
    # the household's rows never: the gutters, the shared list and its item
    for household in ("gutters", "Costco", "Paper towels"):
        assert household not in inner
    (task,) = contents.files["account"]["tasks"]
    assert task["assignee"] == {"$me": True}
    assert task["created_by"] == {"$person": "Husband"}  # another member: a plain name
    assert contents.manifest["member"]["name"] == "Erin"
    assert contents.manifest["classes"]["account"]["rows"]["tasks"] == 1
    # another Themi can't open it, and a changed byte fails the signature
    stranger = other_themi("Stranger")
    with pytest.raises(BundleError):
        open_bundle(data, stranger.pairing.identity(), sender)
    outer = json.loads(data)
    sealed = bytearray(base64.b64decode(outer["sealed"]))
    sealed[-1] ^= 1
    outer["sealed"] = base64.b64encode(bytes(sealed)).decode()
    with pytest.raises(BundleError, match="signature"):
        open_bundle(json.dumps(outer).encode(), other.pairing.identity(), sender)


async def test_history_and_energy_go_only_when_chosen(scenario: Scenario) -> None:
    await erins_things(scenario)
    other = other_themi()
    peer_id = await paired_with(scenario, other)
    data = moves(scenario).bundle(scenario.member("Erin"), peer_id, set())
    sender = other.pairing.peer(ours(scenario).identity().sign_public)
    contents = open_bundle(data, other.pairing.identity(), sender)
    assert set(contents.files) == {"account"}
    assert "dentist" not in json.dumps(contents.files)


async def test_the_move_page_shows_the_dry_run_first(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await erins_things(scenario)
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/migration/move")).text
    assert "What goes" in page and "What stays" in page
    assert "First an admin pairs this Themi" in page
