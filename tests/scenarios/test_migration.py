"""MG1-MG6 (Account Migration Plan): moving a member's account to another Themi. The
scenario's Themi is one side; `other_themi` makes the other, in memory."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import httpx
import pytest

from tests.fixtures.family import adults
from tests.fixtures.web import flash, sign_in, site
from tests.scenarios.harness import Scenario
from tests.scenarios.test_menu import menu_of
from themi import clock
from themi.accounts import SYSTEM, Member, Role
from themi.accounts.store import AccountStore
from themi.channels.outbox import Priority
from themi.core import keys
from themi.migration import crypto
from themi.migration.bundle import BundleError, Contents, Exporter, open_bundle, seal
from themi.migration.cancel import CancelNotices, bundle_sha
from themi.migration.family_link import FamilyLinks, LinkEnded
from themi.migration.importer import MIGRATORS, Importer
from themi.migration.module import NAME, AccountMigrationModule
from themi.migration.moves import Move, MoveRefused, Moves, registry
from themi.migration.pairing import PATH, NotPaired, Pairing, PairingError
from themi.storage import migrations
from themi.storage.db import Database
from themi.storage.secrets import Cipher, Secret, generate_key
from themi_google.connectors.gmail import GmailSync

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
        SYSTEM, erin.id, "google", "erin@example.com", Secret(SECRET_TOKEN)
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


# ----- MG4: import --------------------------------------------------------------------------


def importer_of(other: Other) -> Importer:
    return Importer(other.pairing.db, other.pairing.cipher, other.pairing, registry())


async def erins_routine(scenario: Scenario) -> None:
    """A routine with a step and a tick, and a task waiting on another: links to keep."""
    erin, db, now = scenario.member("Erin"), scenario.app.db, "2028-01-01T00:00:00+00:00"
    routine = db.execute(
        "INSERT INTO routines (member_id, name, starts, created_at) "
        "VALUES (?, 'Morning', '07:00', ?)",
        (erin.id, now),
    )
    item = db.execute(
        "INSERT INTO routine_items (routine_id, title, position, created_at) "
        "VALUES (?, 'Stretch', 0, ?)",
        (routine, now),
    )
    db.execute("INSERT INTO routine_ticks (item_id, day, ticked_at) VALUES (?, ?, ?)",
               (item, "2028-01-01", now))  # fmt: skip
    board = scenario.app.services.get(keys.taskboard)
    first = await board.create(erin, "Book the venue", "call", 1, assignee=erin)
    then = await board.create(erin, "Send the invites", "text", 1, assignee=erin)
    db.execute("UPDATE tasks SET due_before_task = ? WHERE id = ?", (then.id, first.id))


async def moved(scenario: Scenario, choices: set[str] | None = None) -> tuple[Other, bytes]:
    await erins_things(scenario)
    await erins_routine(scenario)
    other = other_themi()
    peer_id = await paired_with(scenario, other)
    data = moves(scenario).bundle(scenario.member("Erin"), peer_id, choices or set())
    return other, data


async def test_a_tampered_or_unpaired_bundle_is_refused(scenario: Scenario) -> None:
    other, data = await moved(scenario)
    outer = json.loads(data)
    outer["sealed"] = outer["sealed"][:-8] + "AAAAAAA="
    with pytest.raises(BundleError):
        importer_of(other).receive(json.dumps(outer).encode())
    stranger = other_themi("Stranger")
    with pytest.raises(NotPaired):
        importer_of(stranger).receive(data)
    assert other.pairing.db.query("SELECT * FROM migration_imports") == []


async def test_her_links_still_resolve(scenario: Scenario) -> None:
    other, data = await moved(scenario)
    importer = importer_of(other)
    staged = importer.receive(data)
    assert staged.member_name == "Erin" and staged.status == "staged"
    assert staged.counts["account"] > 0
    member_id, report = importer.apply(staged.id)
    db = other.pairing.db
    her = db.one("SELECT * FROM members WHERE id = ?", (member_id,))
    assert her is not None and her["name"] == "Erin"
    assert her["role"] == "member" and her["telegram_user_id"] is None
    (books,) = db.query("SELECT * FROM lists WHERE owner_id = ?", (member_id,))
    (piranesi,) = db.query("SELECT * FROM list_items WHERE list_id = ?", (books["id"],))
    assert piranesi["name"] == "Piranesi" and piranesi["added_by"] == member_id
    (routine,) = db.query("SELECT * FROM routines WHERE member_id = ?", (member_id,))
    (stretch,) = db.query("SELECT * FROM routine_items WHERE routine_id = ?", (routine["id"],))
    assert db.query("SELECT * FROM routine_ticks WHERE item_id = ?", (stretch["id"],))
    venue = db.one("SELECT * FROM tasks WHERE title = 'Book the venue'")
    invites = db.one("SELECT * FROM tasks WHERE title = 'Send the invites'")
    assert venue is not None and invites is not None
    assert venue["due_before_task"] == invites["id"] and venue["assignee"] == member_id
    passport = db.one("SELECT * FROM tasks WHERE title LIKE 'Renew%'")
    assert passport is not None and passport["created_by"] is None  # Husband isn't here
    old_list = scenario.app.db.one("SELECT id FROM lists WHERE name = 'Erin''s books to read'")
    assert old_list is not None
    alias = db.one(
        "SELECT new_id FROM migration_aliases WHERE table_name = 'lists' AND old_id = ?",
        (old_list["id"],),
    )
    assert alias is not None and alias["new_id"] == books["id"]
    assert report.brought["tasks"] == 3 and report.skipped == {}


async def test_a_second_import_changes_nothing(scenario: Scenario) -> None:
    other, data = await moved(scenario, {"history"})
    importer = importer_of(other)
    first = importer.receive(data)
    member_id, _ = importer.apply(first.id)
    db = other.pairing.db

    def counts() -> dict[str, int]:
        return {
            t: db.one(f"SELECT COUNT(*) AS n FROM {t}")["n"]  # type: ignore[index]
            for t in ("members", "tasks", "lists", "list_items", "routines", "message_log",
                      "migration_imports", "migration_aliases")
        }  # fmt: skip

    before = counts()
    again = importer.receive(data)
    assert again.id == first.id and again.status == "applied"
    assert importer.apply(again.id)[0] == member_id
    assert counts() == before


async def test_an_older_bundle_is_upgraded(
    scenario: Scenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    await erins_things(scenario)
    other = other_themi()
    peer_id = await paired_with(scenario, other)
    contents = moves(scenario).exporter().export(scenario.member("Erin").id, set())
    contents.manifest["format"] = 0  # as a format-0 Themi wrote it: tasks had "name"
    for task in contents.files["account"]["tasks"]:
        task["name"] = task.pop("title")
    to = ours(scenario).peer_by_id(peer_id)
    data = seal(contents, ours(scenario).identity(), to)
    importer = importer_of(other)
    staged = importer.receive(data)
    with pytest.raises(BundleError, match="format-0"):
        importer.apply(staged.id)

    def from_zero(old: Contents) -> Contents:
        for task in old.files["account"]["tasks"]:
            task["title"] = task.pop("name")
        return old

    monkeypatch.setitem(MIGRATORS, 0, from_zero)
    importer.apply(staged.id)
    assert other.pairing.db.one("SELECT * FROM tasks WHERE title LIKE 'Renew%'") is not None


# ----- MG5: cut-over and hand-over -----------------------------------------------------------


async def erin_moves(scenario: Scenario) -> tuple[Other, Move]:
    await erins_things(scenario)
    other = other_themi()
    peer_id = await paired_with(scenario, other)
    erin = scenario.member("Erin")
    move = await moves(scenario).start(erin, erin, peer_id, set())
    return other, move


async def test_the_cut_over_holds_the_old_copy_and_says_so_once(scenario: Scenario) -> None:
    _, move = await erin_moves(scenario)
    assert move.status == "handover" and move.has_bundle
    erin_heard = scenario.inbox("Erin")
    assert any(m.startswith("Your account has moved to Allie's Themi.") for m in erin_heard)
    await scenario.advance(hours=26)  # a low line: at a good moment, the next morning
    told = [m for m in scenario.inbox("Husband") if "moved" in m]
    assert told == ["Erin has moved to another Themi."]  # once, and nothing of her choices
    result = await scenario.app.services.outbox.send(
        scenario.member("Erin"), "Laundry's done", priority=Priority.NORMAL, kind="chat"
    )
    assert result.status == "refused"  # nothing new reaches her old copy
    replies = await scenario.say("Erin", "what's on today?")
    assert replies and "read-only" in replies[-1] and "Allie's Themi" in replies[-1]


async def test_she_cancels_within_the_window(scenario: Scenario) -> None:
    _, move = await erin_moves(scenario)
    clock.advance(timedelta(days=29))
    back = moves(scenario).cancel(scenario.member("Erin"), move.id)
    assert back.status == "cancelled" and not back.has_bundle
    result = await scenario.app.services.outbox.send(
        scenario.member("Erin"), "Laundry's done", priority=Priority.NORMAL, kind="chat"
    )
    assert result.status != "refused"  # her live account again
    assert scenario.app.db.one("SELECT * FROM tasks WHERE title LIKE 'Renew%'") is not None
    await scenario.run_periodic("migration.purge")
    assert scenario.app.db.one("SELECT * FROM members WHERE name = 'Erin'") is not None


async def test_after_thirty_days_the_old_copy_is_purged_with_receipts(
    scenario: Scenario,
) -> None:
    _, move = await erin_moves(scenario)
    erin_id = scenario.member("Erin").id
    clock.advance(timedelta(days=29))
    await scenario.run_periodic("migration.purge")
    assert moves(scenario).get(move.id).status == "handover"
    clock.advance(timedelta(days=1, hours=1))
    await scenario.run_periodic("migration.purge")
    assert moves(scenario).get(move.id).status == "purged"
    db = scenario.app.db
    assert db.one("SELECT * FROM members WHERE id = ?", (erin_id,)) is None
    assert db.one("SELECT * FROM tasks WHERE title LIKE 'Renew%'") is None
    assert db.query("SELECT * FROM linked_accounts") == []  # her tokens: destroyed
    assert db.query("SELECT * FROM ai_backends WHERE api_key IS NOT NULL") == []
    assert db.one("SELECT * FROM tasks WHERE title = 'Clean the gutters'") is not None
    assert db.one("SELECT * FROM lists WHERE name = 'Costco run'") is not None
    receipts = moves(scenario).receipts(move.id)
    assert receipts["tasks"] == 1 and receipts["linked_accounts"] == 1
    assert receipts["members"] == 1


async def test_both_audit_records_hold_no_contents(scenario: Scenario) -> None:
    other, move = await erin_moves(scenario)
    data = moves(scenario).bundle_of(scenario.member("Erin"), move.id)
    importer = importer_of(other)
    importer.apply(importer.receive(data).id)
    here = scenario.app.db.query("SELECT * FROM migration_audit")
    there = other.pairing.db.query("SELECT * FROM migration_audit")
    assert [(r["direction"], r["event"]) for r in here] == [("out", "moved")]
    assert [(r["direction"], r["event"]) for r in there] == [("in", "received")]
    for row in here + there:
        assert row["member_name"] == "Erin"
        assert json.loads(row["counts"])["account"] > 0
        text = json.dumps(row)
        for content in ("passport", "Piranesi", "books", "dentist"):
            assert content not in text


async def test_a_childs_move_waits_for_the_second_guardian(scenario: Scenario) -> None:
    store = scenario.app.store
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    allie = store.create_child(
        erin, "Alex", date(2026, 8, 14), nickname="Allie", pronouns="she", guardians=adults(store)
    )
    store.add_guardian(erin, allie.id, husband.id)
    other = other_themi()
    peer_id = await paired_with(scenario, other)
    child = store.get_member(allie.id)
    with pytest.raises(MoveRefused, match="alongside a guardian"):
        await moves(scenario).start(erin, child, peer_id, set())
    await moves(scenario).start(erin, erin, peer_id, set())
    waiting = await moves(scenario).start(erin, child, peer_id, set())
    assert waiting.status == "waiting" and not waiting.has_bundle
    assert scenario.app.services.get(keys.moves).hold(child, "chat") is None  # not yet
    with pytest.raises(MoveRefused):
        await moves(scenario).confirm(other_adult(scenario), waiting.id)
    confirmed = await moves(scenario).confirm(husband, waiting.id)
    assert confirmed.status == "handover" and confirmed.has_bundle
    clock.advance(timedelta(days=31))
    await scenario.run_periodic("migration.purge")
    # Husband stays her guardian here: her profile and his link stay (the plan's decision)
    assert store.can_act_for(husband.id, allie.id)


def other_adult(scenario: Scenario) -> Member:
    return scenario.app.store.create_member(SYSTEM, "Gran", Role.MEMBER)


# ----- MG6: the family link ------------------------------------------------------------------


def family_calendar(scenario: Scenario) -> None:
    """The family calendar has the school concert; Husband's own calendar has his dentist."""
    husband = scenario.member("Husband")
    account = scenario.app.store.add_linked_account(
        SYSTEM, husband.id, "google", "husband@example.com", Secret("1//his-token")
    )
    db, now = scenario.app.db, clock.now()
    db.execute(
        "INSERT INTO calendars (account_id, name, calendar_id, created_by_themi) "
        "VALUES (?, 'Family', 'family@group', 1)",
        (account.id,),
    )
    for calendar, event, title in (("family@group", "e1", "School concert"),
                                   ("primary", "e2", "Husband's dentist")):  # fmt: skip
        starts = now + timedelta(days=2)
        db.execute(
            "INSERT INTO calendar_entries (member_id, account_id, calendar_id, event_id, title, "
            "location, starts_at, ends_at, source, fetched_at) VALUES (?, ?, ?, ?, ?, '', ?, "
            "?, 'google', ?)",
            (husband.id, account.id, calendar, event, title, starts.isoformat(),
             (starts + timedelta(hours=1)).isoformat(), now.isoformat()),
        )  # fmt: skip


def to_old(client: httpx.AsyncClient):
    """The new Themi's send, to the scenario's (old) Themi over its website."""

    async def send(url: str, body: dict[str, Any]) -> dict[str, Any]:
        response = await client.post("/migration/link", json=body)
        if response.status_code == 410:
            raise LinkEnded(response.json()["error"])
        if response.status_code != 200:
            raise PairingError(response.json()["error"])
        return response.json()

    return send


async def moved_with_a_link(
    scenario: Scenario,
) -> tuple[Other, FamilyLinks, Member]:
    family_calendar(scenario)
    await erins_things(scenario)
    other = other_themi()
    peer_id = await paired_with(scenario, other)
    erin = scenario.member("Erin")
    move = await moves(scenario).start(erin, erin, peer_id, {"link"})
    data = moves(scenario).bundle_of(erin, move.id)
    importer = importer_of(other)
    member_id, _ = importer.apply(importer.receive(data).id)
    return other, FamilyLinks(other.pairing), other.store.get_member(member_id)


async def test_she_sees_the_family_calendar_and_contacts_read_only(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    _, links, her = await moved_with_a_link(scenario)
    assert links.hers(her) is not None
    seen = (await links.ask(her, "calendar", to_old(site)))["calendar"]
    assert [e["title"] for e in seen] == ["School concert"]  # not anyone's own calendar
    contacts = (await links.ask(her, "contacts", to_old(site)))["contacts"]
    assert contacts == [{"name": "Husband"}]


async def test_nothing_else_of_the_old_household_shows(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    _, links, her = await moved_with_a_link(scenario)
    for what in ("tasks", "messages", "lists"):
        with pytest.raises(PairingError, match="no more"):
            await links.ask(her, what, to_old(site))
    old = scenario.app.services.get(keys.family_links)
    (link,) = old.links("out")
    stale = {"key": link.key, "what": "calendar", "at": "2020-01-01T00:00:00+00:00"}
    stale["from"] = links.pairing.identity().sign_public
    stale["signature"] = crypto.sign(
        links.pairing.identity().sign_private,
        json.dumps({k: stale[k] for k in ("key", "what", "from", "at")}, sort_keys=True).encode(),
    )
    with pytest.raises(PairingError, match="too old"):
        old.answer(stale)
    forged = dict(stale, at=clock.now().isoformat(), signature=stale["signature"])
    with pytest.raises(PairingError, match="isn't signed"):
        old.answer(forged)


async def test_the_old_household_ends_it(scenario: Scenario, site: httpx.AsyncClient) -> None:
    _, links, her = await moved_with_a_link(scenario)
    old = scenario.app.services.get(keys.family_links)
    (link,) = old.links("out")
    with pytest.raises(PermissionError):
        await old.end(scenario.member("Husband"), link.id)  # an admin ends it
    await old.end(scenario.member("Erin"), link.id)
    with pytest.raises(LinkEnded):
        await links.ask(her, "calendar", to_old(site))
    assert links.hers(her) is None  # her side knows now


async def test_she_ends_it(scenario: Scenario, site: httpx.AsyncClient) -> None:
    _, links, her = await moved_with_a_link(scenario)
    mine = links.hers(her)
    assert mine is not None
    await links.end(her, mine.id, to_old(site))
    assert links.hers(her) is None
    (link,) = scenario.app.services.get(keys.family_links).links("out")
    assert link.ended


async def test_the_family_page_without_a_link(scenario: Scenario, site: httpx.AsyncClient) -> None:
    await sign_in(scenario, site, "Husband")
    page = (await site.get("/migration/family")).text
    assert "There's no family link." in page


# ----- MG7: a cancel reaches the new Themi -----------------------------------------------------


def notices_of(other: Other) -> CancelNotices:
    db, cipher = other.pairing.db, other.pairing.cipher
    return CancelNotices(db, other.pairing, lambda: Exporter(db, cipher, registry()))


def to_new(other: Other, heard: list[dict[str, Any]] | None = None):
    """The old Themi's send, straight to the other (new) Themi's answer."""

    async def send(url: str, body: dict[str, Any]) -> dict[str, Any]:
        if heard is not None:
            heard.append(dict(body))
        notices_of(other).answer(body)
        return {"done": True}

    return send


async def brought_in(scenario: Scenario) -> tuple[Other, Move, int, int]:
    """Erin moved, and the new Themi brought her in; returns the import and her id there."""
    other, move = await erin_moves(scenario)
    data = moves(scenario).bundle_of(scenario.member("Erin"), move.id)
    importer = importer_of(other)
    staged = importer.receive(data)
    member_id, _ = importer.apply(staged.id)
    return other, move, staged.id, member_id


async def test_a_cancel_undoes_the_copy_brought_in(scenario: Scenario) -> None:
    other, move, import_id, her_id = await brought_in(scenario)
    there = other.pairing.db
    assert there.one("SELECT * FROM tasks WHERE title LIKE 'Renew%'") is not None
    data = moves(scenario).bundle_of(scenario.member("Erin"), move.id)
    moves(scenario).cancel(scenario.member("Erin"), move.id)
    assert await moves(scenario).notices.send_due(to_new(other)) == 1
    assert there.one("SELECT * FROM members WHERE id = ?", (her_id,)) is None
    assert there.one("SELECT * FROM tasks WHERE title LIKE 'Renew%'") is None
    receipts = notices_of(other).undo_receipts(import_id)
    assert receipts["members"] == 1 and receipts["tasks"] == 1
    events = [r["event"] for r in there.query("SELECT * FROM migration_audit ORDER BY id")]
    assert events == ["received", "cancelled"]
    with pytest.raises(BundleError, match="cancelled"):  # the same bundle, brought again
        importer_of(other).receive(data)
    assert await moves(scenario).notices.send_due(to_new(other)) == 0  # told once


async def test_a_staged_bundle_is_dropped(scenario: Scenario) -> None:
    other, move = await erin_moves(scenario)
    importer = importer_of(other)
    staged = importer.receive(moves(scenario).bundle_of(scenario.member("Erin"), move.id))
    moves(scenario).cancel(scenario.member("Erin"), move.id)
    await moves(scenario).notices.send_due(to_new(other))
    with pytest.raises(BundleError, match="cancelled"):
        importer.apply(staged.id)
    assert other.store.member_by_name("Erin") is None


async def test_an_unreachable_themi_hears_later(
    scenario: Scenario, site: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    other, move, _, her_id = await brought_in(scenario)

    async def away(url: str, body: dict[str, Any]) -> dict[str, Any]:
        raise PairingError("The other Themi didn't answer.")

    monkeypatch.setattr("themi.migration.cancel.post_notice", away)
    csrf = await sign_in(scenario, site, "Erin")
    await site.post("/migration/move", data={"csrf": csrf, "action": "cancel", "move": move.id})
    assert moves(scenario).get(move.id).status == "cancelled"  # cancelled here all the same
    page = (await site.get("/migration/move")).text
    assert "still telling Allie&#39;s Themi" in page
    assert other.pairing.db.one("SELECT * FROM members WHERE id = ?", (her_id,)) is not None
    monkeypatch.setattr("themi.migration.cancel.post_notice", to_new(other))
    clock.advance(timedelta(minutes=15))
    await scenario.run_periodic("migration.notices")
    assert other.pairing.db.one("SELECT * FROM members WHERE id = ?", (her_id,)) is None
    assert "still telling" not in (await site.get("/migration/move")).text


async def test_a_notice_not_signed_or_too_old_changes_nothing(scenario: Scenario) -> None:
    other, move, _, her_id = await brought_in(scenario)
    heard: list[dict[str, Any]] = []

    async def keep(url: str, body: dict[str, Any]) -> dict[str, Any]:
        heard.append(dict(body))
        raise PairingError("not yet")

    moves(scenario).cancel(scenario.member("Erin"), move.id)
    await moves(scenario).notices.send_due(keep)
    (body,) = heard
    with pytest.raises(PairingError, match="signed"):
        notices_of(other).answer({**body, "sha": "0" * 64})
    stranger = other_themi("Stranger")
    with pytest.raises(NotPaired):
        notices_of(other).answer({**body, "from": stranger.pairing.identity().sign_public})
    clock.advance(timedelta(minutes=6))
    with pytest.raises(PairingError, match="too old"):
        notices_of(other).answer(body)
    assert other.pairing.db.one("SELECT * FROM members WHERE id = ?", (her_id,)) is not None


async def test_the_guardians_cancel_takes_her_childs_with_it(scenario: Scenario) -> None:
    store = scenario.app.store
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    allie = store.create_child(
        erin, "Alex", date(2026, 8, 14), nickname="Allie", pronouns="she", guardians=adults(store)
    )
    store.add_guardian(erin, allie.id, husband.id)
    other = other_themi()
    peer_id = await paired_with(scenario, other)
    mine = await moves(scenario).start(erin, erin, peer_id, set())
    hers = await moves(scenario).start(erin, store.get_member(allie.id), peer_id, set())
    hers = await moves(scenario).confirm(husband, hers.id)
    importer = importer_of(other)
    ids = []
    for move in (mine, hers):
        data = moves(scenario).bundle_of(erin, move.id)
        ids.append(importer.apply(importer.receive(data).id)[0])
    heard: list[dict[str, Any]] = []
    moves(scenario).cancel(erin, mine.id)
    assert moves(scenario).get(hers.id).status == "cancelled"
    assert await moves(scenario).notices.send_due(to_new(other, heard)) == 2
    first = scenario.app.db.scalar(
        "SELECT bundle_sha FROM migration_notices WHERE move_id = ?", (hers.id,)
    )
    assert heard[0]["sha"] == first  # hers first
    for member_id in ids:
        assert other.pairing.db.one("SELECT * FROM members WHERE id = ?", (member_id,)) is None


async def test_a_waiting_moves_cancel_tells_nobody(scenario: Scenario) -> None:
    store = scenario.app.store
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    allie = store.create_child(
        erin, "Alex", date(2026, 8, 14), nickname="Allie", pronouns="she", guardians=adults(store)
    )
    store.add_guardian(erin, allie.id, husband.id)
    other = other_themi()
    peer_id = await paired_with(scenario, other)
    await moves(scenario).start(erin, erin, peer_id, set())
    waiting = await moves(scenario).start(erin, store.get_member(allie.id), peer_id, set())
    moves(scenario).cancel(erin, waiting.id)
    assert scenario.app.db.query("SELECT * FROM migration_notices") == []


async def test_a_kept_family_link_ends_with_the_cancel(scenario: Scenario) -> None:
    other, links, her = await moved_with_a_link(scenario)
    erin = scenario.member("Erin")
    move = moves(scenario).open_move(erin.id)
    assert move is not None
    moves(scenario).cancel(erin, move.id)
    assert all(link.ended for link in moves(scenario).links.links("out"))
    await moves(scenario).notices.send_due(to_new(other))
    assert links.hers(her) is None


async def test_the_new_themis_admins_hear_of_it_once(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    """Here, this Themi is the new one: Allie moves in from the other, then calls it off."""
    other = other_themi()
    await paired_with(scenario, other)
    here = other.pairing.peer(ours(scenario).identity().sign_public)
    db, cipher = other.pairing.db, other.pairing.cipher
    contents = Exporter(db, cipher, registry()).export(other.admin.id, set())
    data = seal(contents, other.pairing.identity(), here)
    erin = scenario.member("Erin")
    staged = moves(scenario).receive(erin, data)
    member_id, _, _ = moves(scenario).bring_in(erin, staged.id)

    async def over(url: str, body: dict[str, Any]) -> dict[str, Any]:
        response = await site.post("/migration/notice", json=body)
        if response.status_code != 200:
            raise PairingError(response.json()["error"])
        return response.json()

    old = notices_of(other)
    old.queue(None, here.id, bundle_sha(data))
    assert await old.send_due(over) == 1
    assert scenario.app.db.one("SELECT * FROM members WHERE id = ?", (member_id,)) is None
    await scenario.advance(hours=26)  # a low line: at a good moment
    told = [m for m in scenario.inbox("Erin") if "cancelled" in m]
    assert told == [
        "Allie's move was cancelled on Allie's Themi: the copy brought in here is removed."
    ]
    assert (await site.post("/migration/notice", json={"from": "x"})).status_code == 403


# ----- MG8: the household sees nothing new during the window ---------------------------------


async def test_during_the_window_she_is_in_no_household_list(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin_id = scenario.member("Erin").id
    _, move = await erin_moves(scenario)
    store = scenario.app.store
    assert erin_id not in {m.id for m in store.list_members()}
    assert erin_id not in {m.id for m in store.everyone()}
    assert store.member_by_name("Erin") is None  # nobody here can name her for a task
    account = store.linked_accounts(erin_id)[0]
    scenario.app.db.execute(
        "UPDATE account_uses SET switched_on = 1 WHERE account_id = ?", (account.id,)
    )
    gmail = GmailSync(store, None, scenario.app.services.outbox)  # type: ignore[arg-type]
    assert account.id not in {a.id for a in gmail.due_accounts()}  # nothing new of hers lands
    await sign_in(scenario, site, "Erin")  # she still reads her own copy
    assert (await site.get("/migration/move")).status_code == 200
    moves(scenario).cancel(store.get_member(erin_id), move.id)
    assert store.member_by_name("Erin") is not None  # back
    assert account.id in {a.id for a in gmail.due_accounts()}


def allie_moving(scenario: Scenario) -> tuple[Member, Member, int]:
    """Erin's baby, with Husband her other guardian, in the Baby stage."""
    store = scenario.app.store
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    allie = store.create_child(
        erin, "Alex", date(2026, 8, 14), nickname="Allie", pronouns="she", guardians=adults(store)
    )
    store.add_guardian(erin, allie.id, husband.id)
    scenario.app.services.get(keys.children).turn_on(erin, allie.id, "baby")
    return erin, husband, allie.id


async def test_her_guardians_see_nothing_new_of_a_child_moving(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin, husband, allie_id = allie_moving(scenario)
    store, children = scenario.app.store, scenario.app.services.get(keys.children)
    other = other_themi()
    peer_id = await paired_with(scenario, other)
    await moves(scenario).start(erin, erin, peer_id, set())
    hers = await moves(scenario).start(erin, store.get_member(allie_id), peer_id, set())
    await moves(scenario).confirm(husband, hers.id)
    assert [c.id for c in children.in_stage_now("baby")] == []  # no cues, cards or asks
    assert store.children_of(husband.id) == []
    await sign_in(scenario, site, "Husband")
    assert "Allie" not in (await site.get("/children")).text
    clock.advance(timedelta(days=31))
    await scenario.run_periodic("migration.purge")
    # Husband stays her guardian: her profile is kept here, and she's back for him
    assert [c.id for c in store.children_of(husband.id)] == [allie_id]


async def test_a_cancel_brings_a_child_back(scenario: Scenario) -> None:
    erin, husband, allie_id = allie_moving(scenario)
    store = scenario.app.store
    other = other_themi()
    peer_id = await paired_with(scenario, other)
    mine = await moves(scenario).start(erin, erin, peer_id, set())
    hers = await moves(scenario).start(erin, store.get_member(allie_id), peer_id, set())
    await moves(scenario).confirm(husband, hers.id)
    moves(scenario).cancel(store.get_member(erin.id), mine.id)
    assert [c.id for c in store.children_of(husband.id)] == [allie_id]
    children = scenario.app.services.get(keys.children)
    assert [c.id for c in children.in_stage_now("baby")] == [allie_id]


# ----- MG9: Old household only with a family link ---------------------------------------------


def old_household_shown(scenario: Scenario, member: Member) -> bool:
    menu = menu_of(scenario.app)
    hrefs = {href for _, links in menu.more_groups(member) for href, _, _ in links}
    return "/migration/family" in hrefs and "/migration/family" in menu.pinnable(member)


async def test_old_household_shows_only_with_a_family_link(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    assert not old_household_shown(scenario, erin)  # no link: no entry
    other = other_themi()
    peer_id = await paired_with(scenario, other)
    links = scenario.app.services.get(keys.family_links)
    links.open_in("a-kept-key", peer_id, erin.id, erin.name)  # as if she'd moved in with one
    assert old_household_shown(scenario, erin)
    assert not old_household_shown(scenario, scenario.member("Husband"))
    link = links.hers(erin)
    assert link is not None

    async def gone(url: str, body: dict[str, Any]) -> dict[str, Any]:
        raise LinkEnded("ended")

    await links.end(erin, link.id, gone)
    assert not old_household_shown(scenario, erin)
