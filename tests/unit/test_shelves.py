"""MP11: what goes on each of Browse's shelves, and what a module asks for first."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from themi.config import available_modules
from themi.modules import Module
from themi.modules.base import AccountNeed, ModuleSetup
from themi.modules.groups import AI, BEHIND_THE_SCENES, ModuleGroup
from themi.modules.settings import ModuleSettings, env_field, fields
from themi.modules.shelves import comes_with, if_you_have, ready, to_set_up

FIRST = ModuleGroup("first", "First", "", 10, starter=("b",))
SECOND = ModuleGroup("second", "Second", "", 20)
DEVICES = ModuleGroup("devices", "Devices", "", 30, devices=True)


class Key(ModuleSettings):
    key: str = env_field("KEY", "", ask="The key")


class Extra(ModuleSettings):
    key: str = env_field("KEY", "", ask="The key, if there is one", required=False)
    folded: str = env_field("FOLDED", "")


def make(name: str, group: ModuleGroup = FIRST, **more: Any) -> type[Module]:
    return type(name, (Module,), {"name": name, "title": name, "group": group, **more})


def known(*classes: type[Module]) -> dict[str, type[Module]]:
    return {c.name: c for c in classes}


ACCOUNT = AccountNeed("an account", "/accounts")


@pytest.mark.parametrize(
    ("module", "shelf"),
    [
        (make("plain"), "ready"),
        (make("on_already"), ""),
        (make("builds", requires=("on_already",)), "ready"),
        (make("waits", requires=("plain_off",)), ""),
        (make("account", needs_accounts=ACCOUNT), "if_you_have"),
        (make("setting", settings=Key), "if_you_have"),
        (make("optional_setting", settings=Extra), "ready"),
        (make("paid", cost="Paid, by use"), ""),
        (make("model", AI), ""),
        (make("plumbing", BEHIND_THE_SCENES), ""),
    ],
    ids=lambda v: getattr(v, "name", v),
)
def test_which_shelf_a_module_is_on(module: type[Module], shelf: str) -> None:
    others = [make("on_already"), make("plain_off", AI)]
    every = known(*others, module)
    on = {"on_already"}
    assert (module.name in ready(every, on)) is (shelf == "ready")
    assert (module.name in if_you_have(every, on)) is (shelf == "if_you_have")


def test_ready_has_four_at_most_two_from_a_group_starters_first() -> None:
    every = known(*(make(n) for n in "abc"), *(make(n, SECOND) for n in "xyz"), make("d", DEVICES))
    # b is First's starter; a group that names none starts with all that need no account
    assert ready(every, set()) == ["b", "x", "y", "d"]
    assert ready(every, {"b", "x"}) == ["y", "z", "d", "a"]
    assert ready(every, set(every)) == []


def test_devices_come_first_among_what_needs_setting_up() -> None:
    every = known(
        *(make(n, needs_accounts=ACCOUNT) for n in "ab"),
        *(make(n, DEVICES, needs_accounts=ACCOUNT) for n in "xyz"),
    )
    assert if_you_have(every, set()) == ["x", "y", "z", "a"]


def test_what_comes_on_with_a_module_is_said_in_order() -> None:
    every = known(make("a"), make("b", requires=("a",)), make("c", requires=("a", "b")), make("d"))
    assert comes_with("c", every, {"d"}) == ["a", "b"]
    assert comes_with("c", every, {"a"}) == ["b"]
    assert comes_with("a", every, set()) == []


def test_what_it_asks_for_is_said() -> None:
    assert to_set_up(make("a")) == ""
    assert to_set_up(make("a", needs_accounts=ACCOUNT)) == "An account to link"
    both = make("a", needs_accounts=ACCOUNT, settings=Key)
    assert to_set_up(both) == "An account to link and a setting or two"


def starts_with_nothing(cls: type[Module]) -> bool:
    """Whether a shipped module starts with none of its settings there."""
    setup = ModuleSetup(SimpleNamespace(environment={}), module=cls.name)  # type: ignore[arg-type]
    return cls.build(setup) is not None


# They can be built with no key, and then do nothing: no bot to talk to, no roads, no web.
IDLE_WITHOUT = {"slack", "discord", "telegram", "travel", "web_search"}


def test_the_required_settings_are_the_ones_a_module_cant_start_without() -> None:
    for name, cls in available_modules().items():
        if cls.settings is None:
            continue
        required = [f.name for f in fields(cls.settings) if f.required]
        starts = starts_with_nothing(cls) and name not in IDLE_WITHOUT
        assert starts is (not required), f"{name}: {required}"
