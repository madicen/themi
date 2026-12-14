"""MG1 (Account Migration Plan, "What moves and what stays"): the ownership registry.

Every table Themi keeps says who owns its rows, so a member's account can move to another
Themi and nothing the household owns goes with her:

- `member`: hers. It moves. `by` names the column holding her member id, or `via` names the
  parent table and the column pointing at it (her routine's items are hers through
  `routines`). `choice` marks what moves only if she chooses ("history": chat and what Themi
  learned about her; "energy": the energy model, which moves or resets).
- `household`: the household's. It stays (the family calendar, the car, the pantry, the health
  records her parents keep, the guardian links, this instance's settings).
- `shared`: it stays; she may take a copy (places the family shares, messages passed between
  members).
- `local`: this instance's own workings about her, never carried to another Themi: sign-ins,
  passkeys, linked-account tokens, caches of what Google holds, the outbox. Secrets never
  travel; these rows are purged with her old copy. `by` or `via` as for `member`, when
  her rows can be told apart.

The core declares its tables here (`CORE`); each module declares its own on its class
(`Module.ownership`). A table nobody declares fails `problems`, and so the test suite: a new
feature is migratable from day one. FTS shadow tables follow their index.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from themi.modules.base import Module
    from themi.storage.db import Database


class Ownership(StrEnum):
    MEMBER = "member"
    HOUSEHOLD = "household"
    SHARED = "shared"
    LOCAL = "local"


@dataclass(frozen=True)
class Owned:
    kind: Ownership
    by: str = ""  # the column holding the member's id
    via: tuple[str, str] | None = None  # (parent table, the column pointing at its id)
    choice: str = ""  # "history" or "energy": moves only if she chooses
    # MG3: columns encrypted with this Themi's key: opened for the (sealed) bundle, and
    # encrypted again with the new Themi's key on import. Text tokens, and bytes.
    sealed: tuple[str, ...] = ()
    sealed_bytes: tuple[str, ...] = ()


def member(
    by: str = "member_id",
    *,
    choice: str = "",
    sealed: tuple[str, ...] = (),
    sealed_bytes: tuple[str, ...] = (),
) -> Owned:
    return Owned(Ownership.MEMBER, by=by, choice=choice, sealed=sealed, sealed_bytes=sealed_bytes)


def member_via(
    parent: str, column: str, *, choice: str = "", sealed_bytes: tuple[str, ...] = ()
) -> Owned:
    return Owned(Ownership.MEMBER, via=(parent, column), choice=choice, sealed_bytes=sealed_bytes)


def local(by: str = "member_id") -> Owned:
    return Owned(Ownership.LOCAL, by=by)


def local_via(parent: str, column: str) -> Owned:
    return Owned(Ownership.LOCAL, via=(parent, column))


def tables(declared: dict[str, Owned]) -> Mapping[str, Owned]:
    """A module's declarations, read-only (`Module.ownership`)."""
    return MappingProxyType(declared)


HOUSEHOLD = Owned(Ownership.HOUSEHOLD)
SHARED = Owned(Ownership.SHARED)
LOCAL = Owned(Ownership.LOCAL)  # nobody's rows in particular: purged with nobody
OWNED_BY_SOMEONE = (Ownership.MEMBER, Ownership.LOCAL)  # a `via` parent's kinds
HISTORY = "history"
ENERGY = "energy"

CORE: dict[str, Owned] = {
    # members, and what she set
    "members": member("id", sealed=("birth_date",)),
    "member_preferences": member(),
    "member_tiers": member(),  # trust tiers: reset for the new household's shared things
    "task_mode_preferences": member(),
    "pda_calibration_log": member(),
    "alignment_answers": member(),
    "checkin_reviews": member(),
    "naming_refusals": member(),
    "feedback": member(),
    "feedback_pictures": member(sealed_bytes=("data",)),
    "member_guardians": HOUSEHOLD,  # guardian links: ended, unless a family link keeps them
    "member_identities": local(),
    "invites": local(),
    # chat history and what Themi learned about her: moves if she chooses
    "message_log": member(choice=HISTORY),
    "message_reactions": member(choice=HISTORY),
    "replies": member(choice=HISTORY),
    "reply_tools": member_via("replies", "reply_id", choice=HISTORY),
    "sidecar_log": member(choice=HISTORY),
    "talks": member(choice=HISTORY),
    "facts": member(choice=HISTORY),  # her facts; the household's have no member
    "facts_fts": LOCAL,
    "context_repairs": member(choice=HISTORY),
    "prompt_outcomes": member(choice=HISTORY),
    "triage_corrections": member(choice=HISTORY),
    "journal_entries": member(),
    "journal_fts": LOCAL,
    # the energy model: moves or resets, her choice
    "energy_baseline": member(choice=ENERGY),
    "energy_bundles": member(choice=ENERGY),
    "energy_calibration": member(choice=ENERGY),
    "energy_modifiers": member(choice=ENERGY),
    "energy_signals": member(choice=ENERGY),
    "energy_states": member(choice=ENERGY),
    "energy_relearns": HOUSEHOLD,
    "pauses": member(),
    "breaks": member(),
    "burnout": member(),
    "burnout_handoffs": member_via("burnout", "burnout_id"),
    "habits": member(),
    "body_double_sessions": member(),
    # her tasks, task parts, reminders and lists
    "tasks": member("assignee"),  # Together and shared chores have no assignee: they stay
    "task_runs": member_via("tasks", "task_id"),
    "task_places": member_via("tasks", "task_id"),
    "task_blocks": member(),
    "task_follow_ups": member(),
    "task_snoozes": member(),
    "call_scripts": member_via("tasks", "task_id"),
    "closing_nudges": member_via("tasks", "task_id"),
    "lists": member("owner_id"),  # shared lists have no owner: they stay
    "list_items": member_via("lists", "list_id"),
    "list_wall_removals": HOUSEHOLD,
    "guides": member("owner_id"),
    "guide_originals": member_via("guides", "guide_id", sealed_bytes=("data",)),
    "routines": member(),  # the household's routines have no member
    "routine_items": member_via("routines", "routine_id"),
    "routine_ticks": member_via("routine_items", "item_id"),
    "routine_day_checks": member_via("routines", "routine_id"),
    "routine_item_links": HOUSEHOLD,
    "routine_wall_deletes": HOUSEHOLD,
    "routine_wall_seen": HOUSEHOLD,
    "routine_checks_sent": local(),
    "wall_routine_once": local(),
    "travel_plans": member(),
    "travel_headsups": local(),
    "parcels": member(),
    "parcel_told": member_via("parcels", "parcel_id"),
    "meal_suggestions": member(),
    "email_sender_skips": member(),  # her triage rules move; tokens never do
    "email_audits": member(),
    "email_audit_items": member(),
    "cooking_sessions": member(),
    "cooking_timers": member(),
    # shared: stays, she may take a copy
    "places": SHARED,
    "place_hours": SHARED,
    "place_walkins": SHARED,
    "liaison_items": SHARED,
    # this instance's workings about her: never travel, purged with her old copy
    "login_links": local(),
    "web_sessions": local(),
    "passkeys": local(),
    "passkey_challenges": local(),
    "recovery_codes": local(),
    "oauth_states": local(),
    "linked_accounts": local(),
    "ai_backends": local(),  # her own AI keys are secrets: re-entered on the new Themi
    "ai_routes": local(),
    "ai_calls": local(),
    "callback_tokens": local(),
    "outbox": local(),
    "pending_actions": local(),
    "approval_groups": local(),
    "approval_group_items": local_via("approval_groups", "group_id"),
    "approval_messages": local(),
    "action_audit": local(),
    "rule_messages": local(),
    "server_requests": local(),
    "day_end_sent": local(),
    "morning_summaries": local(),
    "noise_digests": local(),
    "walk_in_asks": local(),
    "web_lookups": local(),
    "step_images": local(),
    "recipe_cards": local(),
    "spotify_links": local(),
    "spotify_states": local(),
    "home_connect_states": local(),
    "keep_accounts": local(),
    "keep_items": local(),
    "litter_codes": local(),
    "safeway_helpers": local(),
    "safeway_jobs": local(),
    "themi_events": local(),
    "calendar_busy": local(),
    "calendar_entries": local(),
    "calendar_reads": local(),
    "calendar_shown_on": local(),
    "calendar_twins": local(),
    "calendars": local_via("linked_accounts", "account_id"),
    "calendar_events": local_via("linked_accounts", "account_id"),
    "calendar_copies": local_via("linked_accounts", "account_id"),
    "member_calendars": local_via("linked_accounts", "account_id"),
    "emails": local_via("linked_accounts", "account_id"),
    "email_sends": local_via("linked_accounts", "account_id"),
    "expected_emails": local_via("linked_accounts", "account_id"),
    "sender_suggestions": local_via("linked_accounts", "account_id"),
    "google_task_inbox": local_via("linked_accounts", "account_id"),
    "google_task_links": local_via("linked_accounts", "account_id"),
    "google_task_lists": local_via("linked_accounts", "account_id"),
    # the household's: stays
    "family": HOUSEHOLD,
    "family_group": HOUSEHOLD,
    "family_home": HOUSEHOLD,
    "household_settings": HOUSEHOLD,
    "action_categories": HOUSEHOLD,
    "rules": HOUSEHOLD,
    "child_changes": HOUSEHOLD,
    "child_change_yes": HOUSEHOLD,
    "grocery_list": HOUSEHOLD,
    "pantry_items": HOUSEHOLD,
    "item_homes": HOUSEHOLD,
    "purchases": HOUSEHOLD,
    "safeway_products": HOUSEHOLD,
    "recipe_books": HOUSEHOLD,
    "recipes": HOUSEHOLD,
    "recipes_fts": HOUSEHOLD,
    "recipe_ingredient_lines": HOUSEHOLD,
    "recipe_prep": HOUSEHOLD,
    "maintenance_items": HOUSEHOLD,
    "maintenance_runs": HOUSEHOLD,
    "laundry_loads": HOUSEHOLD,
    "dishwasher_pace": HOUSEHOLD,
    "appliance_cycles": HOUSEHOLD,
    "devices": HOUSEHOLD,
    "device_states": HOUSEHOLD,
    "catgenie_account": HOUSEHOLD,
    "catgenie_devices": HOUSEHOLD,
    "catgenie_notifications": HOUSEHOLD,
    "litter_counts": HOUSEHOLD,
    "litter_granules": HOUSEHOLD,
    "litter_problems": HOUSEHOLD,
    "litter_states": HOUSEHOLD,
    "feeder_feeds": HOUSEHOLD,
    "feeder_levels": HOUSEHOLD,
    "feeder_problems": HOUSEHOLD,
    "feeder_states": HOUSEHOLD,
    "vacuum_problems": HOUSEHOLD,
    "vacuum_states": HOUSEHOLD,
    "roborock_account": HOUSEHOLD,
    "home_connect_account": HOUSEHOLD,
    "thinq_account": HOUSEHOLD,
    "tuya_account": HOUSEHOLD,
    "tuya_devices": HOUSEHOLD,
    "cozyla_chart_picks": HOUSEHOLD,  # the wall's chore chart is the household's
    "cozyla_chart_skips": HOUSEHOLD,
    "cozyla_chore_sync": HOUSEHOLD,
    "cozyla_chore_ticks": HOUSEHOLD,
    "cozyla_chores": HOUSEHOLD,
    "cozyla_links": HOUSEHOLD,
    "cozyla_routine_ticks": HOUSEHOLD,
    "cozyla_routines": HOUSEHOLD,
    "cozyla_seen": HOUSEHOLD,
    "cozyla_sync": HOUSEHOLD,
    "ourgroceries_seen": HOUSEHOLD,
    "ourgroceries_sync": HOUSEHOLD,
    "tracking_hosts": HOUSEHOLD,
    # this instance itself: stays
    "app_secrets": HOUSEHOLD,
    "module_secrets": HOUSEHOLD,
    "module_reasons": HOUSEHOLD,
    "config_audit": HOUSEHOLD,
    "config_drafts": HOUSEHOLD,
    "config_last_good": HOUSEHOLD,
    "config_restarts": HOUSEHOLD,
    "claim": HOUSEHOLD,
    "meta": HOUSEHOLD,
    "schema_version": HOUSEHOLD,
    "job_queue": HOUSEHOLD,
    "backup_runs": HOUSEHOLD,
    "usage_daily": HOUSEHOLD,
    "usage_limits": HOUSEHOLD,
    "ai_models_gone": HOUSEHOLD,
    "embedding_cache": HOUSEHOLD,
    "exchange_rates": HOUSEHOLD,
    "geocodes": HOUSEHOLD,
}

SHADOW = ("_config", "_data", "_docsize", "_idx", "_content")  # an FTS5 table's own tables


@dataclass(frozen=True)
class Problem:
    track: str
    table: str
    why: str

    def __str__(self) -> str:
        return f"{self.track}: {self.table}: {self.why}"


def virtual_tables(db: Database) -> set[str]:
    return {
        r["name"]
        for r in db.query(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND sql LIKE 'CREATE VIRTUAL%'"
        )
    }


def table_names(db: Database) -> set[str]:
    return {r["name"] for r in db.query("SELECT name FROM sqlite_master WHERE type = 'table'")}


def is_shadow(name: str, virtual: set[str]) -> bool:
    return any(name.endswith(s) and name[: -len(s)] in virtual for s in SHADOW)


def columns(db: Database, table: str) -> set[str]:
    return {r["name"] for r in db.query(f"PRAGMA table_info({table})")}


def registry(modules: Iterable[type[Module]]) -> dict[str, tuple[str, Owned]]:
    """Every declared table: (the track that declares it, its ownership)."""
    found: dict[str, tuple[str, Owned]] = {t: ("core", o) for t, o in CORE.items()}
    for cls in modules:
        for table, owned in cls.ownership.items():
            found[table] = (cls.name, owned)
    return found


def problems(
    db: Database, made_by: Mapping[str, set[str]], declared: Mapping[str, tuple[str, Owned]]
) -> list[Problem]:
    """What's wrong with the registry for this database: a table its track made and doesn't
    declare (or another track declares), a declared table that isn't there, and an owner
    column or parent that doesn't exist. `made_by`: each track's tables."""
    out: list[Problem] = []
    have = table_names(db)
    virtual = virtual_tables(db)
    for track, made in made_by.items():
        for table in sorted(made & have):
            if is_shadow(table, virtual):
                continue
            if table not in declared:
                out.append(Problem(track, table, "no ownership class declared"))
            elif declared[table][0] != track:
                out.append(Problem(track, table, f"declared by {declared[table][0]}"))
    for table, (track, owned) in sorted(declared.items()):
        if table not in have:
            out.append(Problem(track, table, "declared, but there's no such table"))
            continue
        if owned.kind is Ownership.MEMBER and not (owned.by or owned.via):
            out.append(Problem(track, table, "member-owned with no owner column or parent"))
        if owned.by and owned.by not in columns(db, table):
            out.append(Problem(track, table, f"no column {owned.by}"))
        if owned.via is not None:
            parent, column = owned.via
            if parent not in have or column not in columns(db, table):
                out.append(Problem(track, table, f"no parent {parent} by {column}"))
            elif "id" not in columns(db, parent):
                out.append(Problem(track, table, f"its parent {parent} has no id"))
            elif parent not in declared or declared[parent][1].kind not in OWNED_BY_SOMEONE:
                out.append(Problem(track, table, f"its parent {parent} isn't a member's"))
    return out


def build(db: Database, modules: Iterable[type[Module]]) -> dict[str, set[str]]:
    """Apply the core's track and each module's (requirements first) to an empty database,
    and return the tables each track made."""
    from themi.storage import migrations

    migrations.apply(db)
    made: dict[str, set[str]] = {"core": table_names(db)}
    by_name = {cls.name: cls for cls in modules}
    done: set[str] = set()

    def visit(name: str) -> None:
        if name in done or name not in by_name:
            return
        done.add(name)
        cls = by_name[name]
        for first in (*cls.requires, *cls.optional):
            visit(first)
        if cls.migrations:
            before = table_names(db)
            migrations.apply_track(db, cls.name, cls.migrations)
            made[cls.name] = table_names(db) - before

    for name in sorted(by_name):
        visit(name)
    return made
