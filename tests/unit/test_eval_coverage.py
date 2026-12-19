"""EV6: every tool is expected by a case that a real model answers, or says here why not.

Themi grew from about 60 tools to 205 while the evals kept checking 47 of them, and nothing
noticed. A new tool ships with its case in tests/evals/cases.json."""

from __future__ import annotations

import json
from pathlib import Path

from tests.evals.conversation import load
from tests.evals.scoring import load_cases

TOOLS = set(json.loads((Path(__file__).parents[1] / "golden" / "tools.json").read_text()))

A_PICTURE = "starts from a photo; a case sends words only (scenarios cover it with a fake model)"

# No case, and why.
WITHOUT = {
    "guide_from_picture": A_PICTURE,
    "recipe_from_picture": A_PICTURE,
    "tasks_from_picture": A_PICTURE,
    "send_step_picture": "draws a picture, with a model of its own",
    "put_in_google_sheets": "asks which linked Google account, which the evals don't build",
    "list_open_items": "a look-up any case may use; what it finds is already in the prompt",
    "search_memory": "a look-up any case may use",
    "more_tools": "how the model asks for tools it wasn't sent: the router eval's job",
    "put_task_on_wall_list": "the wall's own lists need a linked Cozyla, which isn't built",
    "read_web_page": "follows a web search, which web cases check",
    "show_recipe": "the same send as find_recipe, by the name it gave; recipe cases check that one",
}


def covered() -> set[str]:
    cases = {name for c in load_cases() for name in (*c.expect, *c.expect_any)}
    return cases | {want["tool"] for c in load() for want in c.expect}


def unchecked(tools: set[str]) -> set[str]:
    return tools - covered() - set(WITHOUT)


def test_every_tool_has_an_eval_case_or_a_reason() -> None:
    assert not unchecked(TOOLS), "add a case to tests/evals/cases.json, or a reason here"


def test_a_tool_with_neither_is_caught() -> None:
    assert unchecked({*TOOLS, "brew_tea"}) == {"brew_tea"}


def test_the_reasons_are_about_tools_that_still_need_one() -> None:
    assert set(WITHOUT) <= TOOLS
    assert not set(WITHOUT) & covered()
