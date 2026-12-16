"""EM2b: every outbox kind is declared, so its outcomes teach the right read.

Modules declare their own kinds (`Module.message_kinds`); core's are in
`themi.channels.kinds.CORE`. A kind sent anywhere in `src/` that nobody declares fails
here, so a new kind can't slip past the energy checklist.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tests.fixtures.family import SeededFamily
from themi.config import available_modules
from themi.energy.kinds import CORE_KINDS, ROWS, STEPS, KindTable
from themi.energy.outcomes import OutcomeTracker

SRC = Path(__file__).resolve().parents[2] / "src"
SENDS = {"send", "send_photo", "send_document", "schedule", "send_picture", "notify", "send_nudge"}
TASK_KINDS = {"text", "call", "physical", "errand"}  # a task's kind, not a message's


def _constants() -> dict[str, set[str]]:
    """Module-level `*KIND = "x"` strings, by name, across the code."""
    found: dict[str, set[str]] = {}
    for path in SRC.rglob("*.py"):
        for node in ast.parse(path.read_text()).body:
            if (
                isinstance(node, ast.Assign)
                and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id.endswith("KIND")
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)
            ):
                found.setdefault(node.targets[0].id, set()).add(node.value.value)
    return found


def sent_kinds() -> dict[str, str]:
    """Each kind passed to an outbox send, with a file that sends it."""
    constants = _constants()
    kinds: dict[str, str] = {}
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text())
        local = {
            n.targets[0].id: n.value.value
            for n in tree.body
            if isinstance(n, ast.Assign)
            and len(n.targets) == 1
            and isinstance(n.targets[0], ast.Name)
            and isinstance(n.value, ast.Constant)
            and isinstance(n.value.value, str)
        }
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if node.func.attr not in SENDS:
                continue
            for kw in node.keywords:
                if kw.arg != "kind":
                    continue
                values: set[str] = set()
                if isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                    values = {kw.value.value}
                elif isinstance(kw.value, ast.Name):
                    if kw.value.id in local:
                        values = {local[kw.value.id]}
                    elif len(constants.get(kw.value.id, set())) == 1:
                        values = set(constants[kw.value.id])
                for value in values - TASK_KINDS:
                    kinds.setdefault(value, str(path.relative_to(SRC)))
    return kinds


def declared() -> dict[str, str]:
    rows: dict[str, str] = dict(CORE_KINDS)
    for module in available_modules().values():
        rows.update({kind.name: kind.energy for kind in module.message_kinds})
    return rows


def test_every_kind_sent_is_declared() -> None:
    rows = declared()
    missing = {k: f for k, f in sent_kinds().items() if k not in rows}
    assert not missing, (
        "Declare these in the sending module's `message_kinds` (or `channels.kinds.CORE`), "
        f"answering the Energy Model Plan's kinds table: {missing}"
    )


def test_every_declaration_names_a_row() -> None:
    for module in available_modules().values():
        for kind in module.message_kinds:
            assert kind.energy in ROWS, f"{module.name}: {kind}"


def test_the_scan_finds_kinds() -> None:  # guards the scan itself
    kinds = sent_kinds()
    assert {"task", "email", "laundry", "praise", "server"} <= set(kinds)


def test_undeclared_kinds_teach_receptivity_only() -> None:
    table = KindTable()
    assert table.row("something_new") == "receptivity"
    assert table.step("something_new") == 0


def test_steps() -> None:
    assert STEPS == {"capacity": 1.0, "capacity_half": 0.5, "receptivity": 0.0, "neither": 0.0}


def test_a_conflicting_declaration_keeps_the_first() -> None:
    table = KindTable()
    table.declare("laundry", "capacity")
    table.declare("laundry", "receptivity")
    assert table.row("laundry") == "capacity"
    with pytest.raises(ValueError):
        table.declare("x", "lots")


def test_an_ignored_email_card_teaches_capacity_nothing(family: SeededFamily) -> None:
    table = KindTable()
    table.declare("email", "receptivity")
    table.declare("task", "capacity")
    table.declare("meal", "capacity_half")
    tracker = OutcomeTracker(family.store, table)
    db = family.db
    for i, kind in enumerate(("email", "task", "meal"), start=1):
        db.execute(
            "INSERT INTO prompt_outcomes (member_id, outbox_id, kind, sent_at, hour_of_week, "
            "respond_by) VALUES (?, ?, ?, '2026-10-21T16:00:00+00:00', ?, "
            "'2026-10-21T17:00:00+00:00')",
            (family.erin.id, None, kind, i),
        )
    for row in db.query("SELECT * FROM prompt_outcomes ORDER BY id"):
        tracker._resolve(row, "ignored")
    cells = {r["hour_of_week"]: r for r in db.query("SELECT * FROM energy_baseline")}
    assert set(cells) == {2, 3}  # the email's hour (1) learned nothing
    # half a step moves less than a full one (both hours start from the same prior)
    assert abs(cells[3]["mean"] - 20) < abs(cells[2]["mean"] - 20)
