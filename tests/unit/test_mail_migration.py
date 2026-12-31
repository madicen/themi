"""IN3a: stored mail renamed and added to in place, in a database with a row in every table."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.unit.test_connections_migration import counts, full_at, pointing_at
from themi.config import available_modules
from themi.migration import ownership
from themi.storage import migrations
from themi.storage.db import Database

BEFORE = 235
MAIL = (  # labels, then (in the inbox, unread, tab) after
    (["INBOX", "UNREAD"], (1, 1, "")),
    (["UNREAD", "CATEGORY_UPDATES", "INBOX"], (1, 1, "updates")),
    (["CATEGORY_PROMOTIONS"], (0, 0, "promotions")),
    (["INBOX", "CATEGORY_PERSONAL", "Label_7"], (1, 0, "")),
    ([], (0, 0, "")),
)


@pytest.fixture
def full(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Database:
    db = full_at(BEFORE, tmp_path, monkeypatch)
    for number, (labels, _) in enumerate(MAIL, start=2):
        db.execute(
            "INSERT INTO emails (id, account_id, gmail_id, thread_id, from_address, labels, "
            "received_at, created_at) VALUES (?, 1, ?, 't', 'a@b.example', ?, '2026', '2026')",
            (number * 10, f"g{number}", json.dumps(labels)),
        )
    db.execute(
        "UPDATE linked_accounts SET gmail_tabs = ?",
        (json.dumps({"CATEGORY_UPDATES": False, "CATEGORY_SOCIAL": True}),),
    )
    return db


def test_every_row_id_and_link_to_an_email_stays(full: Database) -> None:
    children = pointing_at(full, "emails")
    links = {
        t: full.query(f'SELECT rowid, * FROM "{t}" ORDER BY rowid')
        for t in children
    }  # fmt: skip
    before, ids = counts(full), full.query("SELECT id, gmail_id FROM emails ORDER BY id")
    sends = full.query("SELECT idempotency_key, gmail_id FROM email_sends")
    assert len(children) >= 4 and sends

    assert migrations.apply(full)[0] == BEFORE + 1

    now = counts(full)
    now["google_task_inbox"] = now["voice_inbox"]  # IN18: its name since
    now["action_categories"] -= 1  # F115 adds one, vacuum_part
    assert {t: n for t, n in now.items() if t in before} == before
    for table, rows in links.items():
        assert full.query(f'SELECT rowid, * FROM "{table}" ORDER BY rowid') == rows
    after = full.query("SELECT id, service_id AS gmail_id FROM emails ORDER BY id")
    assert after == ids
    assert full.query("SELECT idempotency_key, service_id AS gmail_id FROM email_sends") == sends


def test_old_mail_gets_what_its_labels_said(full: Database) -> None:
    migrations.apply(full)
    rows = full.query("SELECT in_inbox, unread, tab, copy_of FROM emails WHERE id > 1 ORDER BY id")
    assert [tuple(r.values()) for r in rows] == [(*said, None) for _, said in MAIL]
    tabs = full.scalar("SELECT tabs FROM linked_accounts")
    assert json.loads(tabs) == {"updates": False, "social": True}


def test_one_message_is_still_stored_once_per_account(full: Database) -> None:
    migrations.apply(full)
    insert = (
        "INSERT OR IGNORE INTO emails (account_id, service_id, thread_id, from_address, "
        "received_at, created_at) VALUES (1, 'g2', 't', 'a@b.example', '2026', '2026')"
    )
    before = full.scalar("SELECT COUNT(*) FROM emails")
    full.execute(insert)
    assert full.scalar("SELECT COUNT(*) FROM emails") == before


def test_a_new_themi_with_every_module_starts(tmp_path: Path) -> None:
    """The core's migrations run first, so a module's old one meets the column's new name."""
    db = Database(tmp_path / "new.db")
    ownership.build(db, available_modules().values())
    assert db.scalar("SELECT COUNT(*) FROM emails") == 0
