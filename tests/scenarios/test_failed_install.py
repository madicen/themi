"""AR2: a module whose install raises leaves nothing behind, wherever it registered.

SP1 took back what it added to the services and tools. What it added to the energy model,
the outbox and another module's lists stayed, and ran for a module that was off."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

from tests.fakes.wiring import family_modules
from tests.fixtures.family import SeededFamily
from tests.scenarios.test_module_order import hooks
from themi.app import App, build_app
from themi.channels.kinds import MessageKind
from themi.core import keys
from themi.energy import EnergyModel
from themi.modules import Module, ModuleContext, StartReport


def never(*args: Any, **kwargs: Any) -> Any:
    raise AssertionError("the hook of a module that's off ran")


class HalfWay(Module):
    """Registers with everything a module can reach, then raises."""

    name = "half_way"
    child_safe_kinds = ("half_way_kind",)
    message_kinds = (MessageKind("half_way_kind", "neither"),)

    def install(self, ctx: ModuleContext) -> None:
        s = ctx.services
        assert s.energy is not None
        s.energy.declare_input("half_way_input", "Half way", "half way", ("half_way_source",), 0.5)
        s.energy.add_condition("half_way", lambda member, day: True, "half_way_input")
        s.energy.add_load_source("half_way", lambda *a: [], "half_way_input")
        s.outbox.sent_listeners.append(never)
        s.outbox.gates["half_way_kind"] = never  # type: ignore[assignment]
        s.get(keys.taskboard).change_listeners.append(never)
        ctx.scheduler.handler("half_way.job")(never)
        ctx.periodic("half_way.tick", timedelta(minutes=1), never)
        ctx.command("/halfway", never, "Half way")  # type: ignore[arg-type]
        ctx.button("half_way", never)  # type: ignore[arg-type]
        raise RuntimeError("half way")


def build(family: SeededFamily, *extra: Module) -> tuple[App, StartReport]:
    report = StartReport(template="family")
    modules = [m for m in family_modules() if m.name != "telegram"]
    app = build_app(family.db, family.store.cipher, None, modules=[*modules, *extra], report=report)
    return app, report


def test_a_failed_install_leaves_nothing_behind(family: SeededFamily) -> None:
    without, _ = build(family)
    expected = hooks(without)
    app, report = build(family, HalfWay())
    assert report.modules["half_way"].reason == "it couldn't start: half way"  # it got there
    assert hooks(app) == expected

    s = app.services
    assert isinstance(s.energy, EnergyModel) and app.scheduler is not None
    assert "half_way" not in repr(vars(s.energy))
    assert "half_way" not in repr(vars(s.energy.modifiers))
    assert "half_way_kind" not in repr(vars(s.energy.kinds))
    assert "half_way_input" not in s.store.tracking_inputs()
    assert "half_way_kind" not in s.outbox.child_safe
    assert never not in s.outbox.sent_listeners
    assert never not in s.get(keys.taskboard).change_listeners
    assert "half_way.job" not in app.scheduler._handlers


def test_what_installed_before_it_stays(family: SeededFamily) -> None:
    app, report = build(family, HalfWay())
    assert [name for name, status in report.modules.items() if status.state == "failed"] == [
        "half_way"
    ]
    s = app.services
    assert s.outbox.sent_listeners and s.get(keys.taskboard).change_listeners
    assert "task" in s.energy.kinds.rows  # type: ignore[union-attr]


def test_without_a_report_the_error_still_goes_up(family: SeededFamily) -> None:
    with pytest.raises(RuntimeError, match="half way"):
        build_app(
            family.db,
            family.store.cipher,
            None,
            modules=[*(m for m in family_modules() if m.name != "telegram"), HalfWay()],
        )
