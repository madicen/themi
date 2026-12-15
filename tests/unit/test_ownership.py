"""MG1: every table Themi keeps declares who owns its rows (Account Migration Plan, "What
moves and what stays"). A new feature that declares nothing fails here."""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar

from themi.config import available_modules
from themi.migration import ownership as own
from themi.modules.base import Module
from themi.storage.db import Database


def test_every_table_has_an_ownership_class() -> None:
    modules = list(available_modules().values())
    db = Database(":memory:")
    made = own.build(db, modules)
    found = own.problems(db, made, own.registry(modules))
    assert [str(p) for p in found] == []
    kinds = {owned.kind for _, owned in own.registry(modules).values()}
    assert kinds == set(own.Ownership)


def test_the_plans_rows(tmp_path: Path) -> None:
    """The plan's table: what's hers moves, the household's stays, secrets never travel."""
    declared = own.registry(available_modules().values())
    kind = {table: owned.kind for table, (_, owned) in declared.items()}
    for table in ("members", "member_preferences", "member_tiers", "tasks", "routines",
                  "lists", "message_log", "energy_signals", "expense_entries",
                  "email_sender_skips"):  # fmt: skip
        assert kind[table] is own.Ownership.MEMBER, table
    for table in ("family", "grocery_list", "member_guardians", "child_logs", "milestones",
                  "recipes", "trips"):  # fmt: skip
        assert kind[table] is own.Ownership.HOUSEHOLD, table
    for table in ("linked_accounts", "passkeys", "web_sessions", "ai_backends", "oauth_states"):
        assert kind[table] is own.Ownership.LOCAL, table
    assert declared["message_log"][1].choice == own.HISTORY
    assert declared["energy_states"][1].choice == own.ENERGY


def test_a_module_that_declares_nothing_fails(tmp_path: Path) -> None:
    schema = tmp_path / "schema"
    schema.mkdir()
    (schema / "0001_things.sql").write_text(
        "CREATE TABLE widget_things (id INTEGER PRIMARY KEY, member_id INTEGER);\n"
        "CREATE TABLE widget_parts (id INTEGER PRIMARY KEY, thing_id INTEGER);\n"
    )

    class Widgets(Module):
        name = "widgets"
        migrations = schema

    others = [m for m in available_modules().values() if m.name != "widgets"]
    db = Database(":memory:")
    made = own.build(db, [*others, Widgets])
    found = own.problems(db, made, own.registry([*others, Widgets]))
    assert {(p.track, p.table) for p in found} == {
        ("widgets", "widget_things"),
        ("widgets", "widget_parts"),
    }

    class Declared(Module):
        name = "widgets"
        migrations = schema
        ownership: ClassVar = {
            "widget_things": own.member(),
            "widget_parts": own.member_via("widget_things", "thing_id"),
        }

    assert own.problems(db, made, own.registry([*others, Declared])) == []

    class Wrong(Module):
        name = "widgets"
        migrations = schema
        ownership: ClassVar = {
            "widget_things": own.member("owner_id"),  # no such column
            "widget_parts": own.member_via("widget_things", "thing_id"),
            "widget_gone": own.HOUSEHOLD,  # no such table
        }

    whys = {p.why for p in own.problems(db, made, own.registry([*others, Wrong]))}
    assert whys == {"no column owner_id", "declared, but there's no such table"}
