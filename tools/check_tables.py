"""Fail if code changes another feature's table (AR6b).

A table belongs to the feature that keeps it; the rest of Themi asks that feature to change
it (the task list's `send_nudge`, the outbox's `withdraw`), so what a change means is in one
place. Whose each is:

- a module's own table (`Module.ownership`): its files, those named like the one its class is
  in (`trips.py`: `trip_wall.py`), and those in ALSO;
- the core's: `WRITERS`, beside `CORE` in `themi.migration.ownership`.

Moving a member's account touches every table there is, so `themi.migration` may.

It also fails when:
- code outside `themi.channels` reads a table in ASKED_FOR: there are methods for every
  question (AR6a);
- a core migration made since AR6b makes a feature's table. The module's own track is where it
  goes (CR6).

KNOWN lists the breaches there were when this was written. A new one fails; so does a KNOWN
entry that's gone, so the list can only shrink.

Usage: python tools/check_tables.py [src root]   (defaults to src)
"""

from __future__ import annotations

import ast
import re
import sys
from collections.abc import Iterator, Mapping
from fnmatch import fnmatchcase
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

WRITE = re.compile(
    r"\b(?:INSERT\s+(?:OR\s+[A-Z]+\s+)?INTO|REPLACE\s+INTO|UPDATE(?:\s+OR\s+[A-Z]+)?|DELETE\s+FROM)"
    r"\s+([a-z_][a-z0-9_]*)"
)
READ = re.compile(r"\b(?:FROM|JOIN)\s+([a-z_][a-z0-9_]*)")
MADE = re.compile(
    r"\bCREATE\s+(?:VIRTUAL\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([a-z_][a-z0-9_]*)", re.I
)

# The files a module's tables are changed in, besides those named like its own.
ALSO: dict[str, tuple[str, ...]] = {
    "account_migration": ("themi.migration.*",),
    "cooking": ("themi_home.cookbook_edit",),
    "cozyla_chores": ("themi_cozyla.routines_wall",),
    "cozyla_todos": ("themi_cozyla.cozyla_lists",),
    "lg_fridge": ("themi_home.fridge_*",),
    "slack": ("themi.channels.slack",),
    "smarthq": ("themi_home.connectors.smarthq*", "themi_home.oven*"),
    "spending": ("themi_home.expense*",),
    "spotify": ("themi_home.music",),
}
# The same for one of `WRITERS`' files: a feature kept in several.
ALSO_WITH: dict[str, tuple[str, ...]] = {
    "themi_home.recipes": (
        "themi_home.cookbook_*", "themi_home.web_recipes", "themi_home.recipe_groceries",
    ),
    "themi_google.parcel*": ("themi_google.deliveries",),
}  # fmt: skip
EVERY_TABLE = "themi.migration.*"  # an account's move takes its rows out of each
ASKED_FOR = {"outbox": "themi.channels.*"}

# A core migration after this one may only make a table the core's own packages keep.
LAST_OLD_MIGRATION = 218
CORE_PACKAGES = (
    "themi.accounts", "themi.ai", "themi.autonomy", "themi.backup", "themi.channels",
    "themi.modules", "themi.storage", "themi.scheduler", "themi.updates", "themi.usage",
)  # fmt: skip

# (file relative to the src root, table it changes that isn't its own).
KNOWN: frozenset[tuple[str, str]] = frozenset(
    {
        ("themi/channels/telegram.py", "meta"),
        ("themi/standard/burnout.py", "habits"),
        ("themi/standard/checkin_reviews.py", "habits"),
        ("themi/standard/wrong_replies.py", "replies"),
        ("themi/web/ai_pages.py", "members"),
        ("themi/web/welcome.py", "meta"),
        ("themi_cozyla/cozyla_lists.py", "list_items"),
        ("themi_cozyla/cozyla_lists.py", "lists"),
        ("themi_cozyla/routines_wall.py", "routine_items"),
        ("themi_cozyla/routines_wall.py", "wall_routine_once"),
        ("themi_google/calendar_copies.py", "calendar_entries"),
        ("themi_google/calendar_copies.py", "members"),
        ("themi_google/connectors/gcal/sync.py", "family"),
        ("themi_google/connectors/gmail/sync.py", "linked_accounts"),
        ("themi_google/email_audit.py", "emails"),
        ("themi_google/email_buttons.py", "emails"),
        ("themi_google/events.py", "calendar_entries"),
        ("themi_google/expected.py", "emails"),
        ("themi_google/parcel_reread.py", "emails"),
        ("themi_google/triage.py", "email_audit_items"),
        ("themi_google/triage.py", "emails"),
        ("themi_google/triage.py", "sender_suggestions"),
        ("themi_home/buying.py", "list_items"),
        ("themi_home/connectors/catgenie/client.py", "devices"),
        ("themi_home/connectors/homeconnect/client.py", "devices"),
        ("themi_home/connectors/ourgroceries/mirror.py", "grocery_list"),
        ("themi_home/connectors/roborock/client.py", "devices"),
        ("themi_home/connectors/thinq/client.py", "devices"),
        ("themi_home/connectors/tuya/client.py", "devices"),
        ("themi_home/dishwasher.py", "appliance_cycles"),
        ("themi_home/dishwasher.py", "device_states"),
        ("themi_home/laundry.py", "appliance_cycles"),
        ("themi_home/litter_box.py", "catgenie_devices"),
        ("themi_home/maintenance.py", "calendar_events"),
        ("themi_home/music.py", "spotify_links"),
        ("themi_home/oven.py", "cooking_timers"),
        ("themi_home/pantry.py", "emails"),
        ("themi_home/web/recipe_pages.py", "recipe_books"),
    }
)


def dotted(src: Path, path: Path) -> str:
    return ".".join(path.relative_to(src).with_suffix("").parts).removesuffix(".__init__")


def statements(path: Path) -> Iterator[tuple[int, str]]:
    """Each string in a file, with `{}` where an f-string's value goes: (line, text)."""
    tree = ast.parse(path.read_text(), filename=str(path))
    parts: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            parts |= {id(value) for value in node.values}
            yield (
                node.lineno,
                "".join(str(v.value) if isinstance(v, ast.Constant) else "{}" for v in node.values),
            )
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in parts:
            yield node.lineno, node.value


def allowed(name: str, homes: tuple[str, ...]) -> bool:
    return any(fnmatchcase(name, home) for home in (*homes, EVERY_TABLE))


def breaches(src: Path, homes: Mapping[str, tuple[str, ...]]) -> list[tuple[str, int, str, str]]:
    """Every use of a table that's another's: (file, line, table, "changes" or "reads")."""
    found = []
    for path in sorted(src.rglob("*.py")):
        name = dotted(src, path)
        rel = path.relative_to(src).as_posix()
        for line, text in statements(path):
            for table in WRITE.findall(text):
                if table in homes and not allowed(name, homes[table]):
                    found.append((rel, line, table, "changes"))
            for table in READ.findall(text):
                theirs = table in ASKED_FOR and not allowed(name, (ASKED_FOR[table],))
                if theirs and not WRITE.search(text):
                    found.append((rel, line, table, "reads"))
    return found


def new_core_tables(src: Path, homes: Mapping[str, tuple[str, ...]]) -> list[str]:
    out = []
    for path in sorted((src / "themi" / "storage" / "schema").glob("*.sql")):
        if int(path.name.split("_")[0]) <= LAST_OLD_MIGRATION:
            continue
        for table in MADE.findall(path.read_text()):
            # no home declared: `tests/unit/test_ownership.py` asks for its owner first
            home = homes.get(table, ("",))
            if not all(h.startswith(CORE_PACKAGES) for h in home):
                out.append(
                    f"themi/storage/schema/{path.name}: makes {table}, a feature's table; put it "
                    "in the module's own track (`Module.migrations`)"
                )
    return out


def problems(
    src: Path,
    homes: Mapping[str, tuple[str, ...]],
    known: frozenset[tuple[str, str]] = KNOWN,
) -> list[str]:
    found = breaches(src, homes)
    out = [
        f"{rel}:{line}: {does} {table}, which {' and '.join(homes.get(table, ('?',)))} keeps; "
        "use or add a method there"
        for rel, line, table, does in found
        if (rel, table) not in known
    ]
    seen = {(rel, table) for rel, _, table, _ in found}
    out += [
        f"{rel}: no longer changes {table}; remove it from KNOWN in tools/check_tables.py"
        for rel, table in sorted(known - seen)
    ]
    return out + new_core_tables(src, homes)


def real_homes() -> dict[str, tuple[str, ...]]:
    """Each table's files, as Themi declares them."""
    from themi.config import available_modules
    from themi.migration.ownership import WRITERS

    homes: dict[str, tuple[str, ...]] = {
        table: (home, *ALSO_WITH.get(home, ()))
        for home, tables in WRITERS.items()
        for table in tables
    }
    for cls in available_modules().values():
        named_like = cls.__module__.removesuffix("s") + "*"
        for table in cls.ownership:
            homes[table] = (named_like, *ALSO.get(cls.name, ()))
    return homes


def main(argv: list[str]) -> int:
    src = Path(argv[1]) if len(argv) > 1 else REPO_ROOT / "src"
    found = problems(src, real_homes())
    for line in found:
        print(line)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
