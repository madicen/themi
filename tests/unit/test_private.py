"""TP2: Private, and what it keeps off."""

from __future__ import annotations

import tomllib
from typing import Any

import pytest

from themi.config import (
    InstanceConfig,
    as_toml,
    available_modules,
    parse_config,
    resolve_modules,
    resolve_start,
)
from themi.modules import STAYS_HOME, Module, ModuleSetup, Outside
from themi.modules.planning import Planner
from themi.modules.store import Draft
from themi.settings import Settings, SettingsError
from themi.storage.secrets import generate_key

PRIVATE = "[core]\nprivate = true\n"
GOOGLE = {"GOOGLE_CLIENT_ID": "id", "GOOGLE_CLIENT_SECRET": "secret"}


def config(text: str = "") -> InstanceConfig:
    return parse_config(tomllib.loads(text))


def settings(**env: str) -> Settings:
    return Settings.load({"THEMI_SECRET_KEY": generate_key(), **env})


class Base(Module):
    group = None
    outside = STAYS_HOME


def fake(name: str, **attrs: Any) -> type[Module]:
    return type(name, (Base,), {"name": name, "title": name.title(), **attrs})


KNOWN = {
    c.name: c
    for c in (
        fake("brain", kind="ai", outside=Outside("your server", "address")),
        fake("cloud", kind="ai", outside=Outside("Cloud Co")),
        fake("post", outside=Outside("the post office")),
        fake("stamps", requires=("post",)),
        fake("album", requires=("stamps",)),
        fake("book", outside=Outside("Cloud Co", "part", "sharing it")),
        fake("notes"),
    )
}


def planner(cfg: InstanceConfig, draft: Draft | None = None) -> Planner:
    return Planner(cfg, KNOWN, lambda _: ("brain", "cloud", "stamps", "post"), draft or Draft())


def test_it_is_off_unless_said_and_kept_in_the_file() -> None:
    assert not config().private
    on = config(PRIVATE)
    assert on.private and "private = true" in as_toml(on)
    with pytest.raises(SettingsError, match="private is true or false"):
        config('[core]\nprivate = "yes"\n')


@pytest.mark.parametrize("template", ["family", "work", "empty"])
def test_nothing_that_goes_outside_starts(template: str) -> None:
    modules, report = resolve_start(
        config(f'template = "{template}"\nmodules = ["+weather"]\n{PRIVATE}'), settings(**GOOGLE)
    )
    assert report.private
    for module in modules:
        assert module.outside and module.outside.when != "always", module.name
    status = report.modules["weather"]
    assert status.state == "private" and status.reason.startswith("it contacts Open-Meteo")
    assert not [s for s in report.modules.values() if s.state == "failed"]


def test_nothing_kept_off_is_even_built() -> None:
    def boom(cls: type[Module], setup: ModuleSetup) -> Module:
        raise AssertionError("built")

    known = dict(available_modules())
    known["weather"] = type("W", (known["weather"],), {"build": classmethod(boom)})
    _, report = resolve_start(config(f'modules = ["+weather"]\n{PRIVATE}'), settings(), known)
    assert report.modules["weather"].state == "private"


def test_what_needs_one_kept_off_goes_with_it_and_is_no_problem() -> None:
    text = f'modules = ["+parcels"]\n{PRIVATE}'
    modules, report = resolve_start(config(text), settings(**GOOGLE))
    assert "urgent_senders" not in {m.name for m in modules}  # stays home itself; needs Gmail
    assert report.modules["urgent_senders"].state == "private"
    assert report.modules["urgent_senders"].reason == "it needs gmail, imap_mail or outlook_mail"
    assert not any("parcels" in p for p in report.problems)
    assert resolve_modules(config(text), settings(**GOOGLE))  # strict: it starts too


def test_without_private_the_family_is_as_it_was() -> None:
    modules, report = resolve_start(config(), settings(**GOOGLE))
    assert {"gmail", "gemini"} <= {m.name for m in modules}
    assert "private" not in {s.state for s in report.modules.values()}


# ----- the planner ------------------------------------------------------------------------


def test_the_planner_leaves_out_what_private_holds_and_keeps_it_asked_for() -> None:
    p = planner(config(PRIVATE))
    assert p.desired() == ["brain"]
    assert p.held() == ["cloud", "stamps", "post"]
    assert p.why_held("post") == "it contacts the post office"
    assert p.why_held("stamps") == "it needs Post, and it contacts the post office"
    made = p.as_config()
    assert made.added == () and made.removed == () and made.private


def test_turning_on_one_that_goes_outside_says_why_not() -> None:
    p = planner(config(PRIVATE))
    change = p.turn_on_many(["notes", "album", "book"])
    assert change.on == ("notes", "book")  # book goes outside for one thing only
    assert change.held == (("album", "it needs Post, and it contacts the post office"),)


def test_the_last_ai_is_the_last_one_that_can_run() -> None:
    p = planner(config(PRIVATE))
    assert p.turn_off("brain").kept  # cloud is asked for, but Private holds it


def test_a_switch_waits_in_the_draft_and_can_be_undone() -> None:
    p = planner(config())
    before = p.draft.switches()
    p.set_private(True)
    p.draft.note(1, "turned Private on", before)
    assert p.draft.count() == 1 and not p.draft.is_empty()
    assert p.private and p.desired() == ["brain"] and p.as_config().private
    p.draft.undo_last()
    assert p.draft.is_empty() and not p.private
    p.set_private(False)
    assert p.draft.private is None  # as it is already


def test_lifting_it_finds_everything_still_asked_for() -> None:
    p = planner(config(PRIVATE))
    p.set_private(False)
    assert p.desired() == ["brain", "cloud", "stamps", "post"]
    assert "private" not in p.as_config().core


def test_a_template_switch_says_what_private_would_hold() -> None:
    p = Planner(config(PRIVATE), KNOWN, {"family": ("brain",), "big": tuple(KNOWN)}.__getitem__)
    switch = p.switch_template("big")
    assert switch.on == ("book", "notes")
    assert switch.held == ("cloud", "post", "stamps", "album")
