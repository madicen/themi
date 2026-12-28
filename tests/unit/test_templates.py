"""TP5: every installed template is one someone can start with, and its card says what it is."""

from __future__ import annotations

from dataclasses import replace

import pytest

from themi.config import (
    available_modules,
    installed_templates,
    load_template,
    parse_config,
    template_packages,
    template_problems,
)
from themi.modules.planning import Planner
from themi.web.template_pages import template_card

KNOWN = available_modules()


def planner(data: dict[str, object]) -> Planner:
    return Planner(parse_config(data), KNOWN, lambda n: load_template(n).modules)


@pytest.mark.parametrize("name", sorted(template_packages()))
def test_a_template_is_whole(name: str) -> None:
    template = load_template(name)
    problems = template_problems(template, KNOWN)
    if name == "empty":  # a new Themi adds the website's chat to it (`themi keygen`)
        problems.remove("it has no way to chat")
    assert problems == []
    assert template.name == name


def test_what_is_missing_is_said() -> None:
    work = load_template("work")
    without = replace(work, modules=tuple(m for m in work.modules if m != "google"))
    assert "gmail needs google" in template_problems(without, KNOWN)
    odd = replace(work, modules=("nothing_like_it",), roles={}, persona="", who="")
    assert template_problems(odd, KNOWN) == [
        "there's no module called nothing_like_it",
        "it has no AI provider",
        "it has no way to chat",
        "it has no admin's role",
        "it has no member's role",
        "it has no who",
        "it has no persona",
    ]


def test_the_picker_starts_with_family_and_ends_with_empty() -> None:
    names = [t.name for t in installed_templates()]
    assert names[0] == "family" and names[-1] == "empty"
    assert len({t.title for t in installed_templates()}) == len(names)


def test_a_card_works_out_what_it_needs() -> None:
    card = template_card(load_template("work"), planner({"template": "family"}), False)
    assert card.needs == "Slack and a Google account"
    assert "Web search" in card.better_with and not card.without and not card.little_left


def test_a_card_says_what_private_takes() -> None:
    work = template_card(load_template("work"), planner({}), True)
    assert work.little_left and work.without.startswith("Google accounts")
    assert "Google" not in work.needs and "Slack" not in work.needs
    family = template_card(load_template("family"), planner({}), True)
    assert family.current and family.without and not family.little_left


def test_a_new_themi_keeps_its_only_chat() -> None:
    new = planner({"template": "empty", "modules": ["+web_chat"]})
    switch = new.switch_template("family")
    assert "web_chat" not in [n for n, _ in switch.off]
    new.use_template("family")
    assert "web_chat" in new.desired()
    old = planner({"template": "work", "modules": ["+web_chat"]})
    assert "web_chat" in [n for n, _ in old.switch_template("family").off]


def test_a_switch_with_private_leaves_out_what_it_keeps_off() -> None:
    now = planner({"template": "empty", "modules": ["+web_chat"]})
    switch = now.switch_template("family", private=True)
    assert "gmail" in switch.held and "gmail" not in switch.on
    assert "tasks" in switch.on and not now.private
