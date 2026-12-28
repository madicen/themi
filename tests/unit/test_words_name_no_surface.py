"""CH7: Themi talks on several surfaces, so its fixed words don't say "Telegram" unless they
mean Telegram itself. A docstring, a comment and a setup guide may."""

from __future__ import annotations

import ast
import re
from pathlib import Path

SRC = Path(__file__).parents[2] / "src"

# Where the words are about Telegram itself, and why.
ABOUT_TELEGRAM = {
    "themi/channels/telegram.py": "its own file",
    "themi/standard/telegram.py": "its own module",
    "themi/channels/channel_set.py": "each surface's own name, for the persona (HH1)",
    "themi/accounts/setup.py": "pairing with the bot",
    "themi/outside.py": "what the command line contacts to check a bot token",
    "themi/web/private_page.py": "why its sign-in links stop with Private on",
    "themi/web/templates/private.html": "the same, on the page",
    "themi/cli.py": "the commands that run and pair the bot",
    "themi/runtime.py": "logs about its connection",
    "themi/autonomy/engine.py": "the history's name for each surface",
    "themi/web/site.py": "the ways this Themi has to get a sign-in link, and to chat",
    "themi/web/welcome.py": "the ways to chat that can be added",
    "themi/web/templates/family.html": "an invite's own words, when Telegram is on",
    "themi_home/liaison.py": "the family group, which is a Telegram group",
}


def _in_python(path: Path) -> list[str]:
    tree = ast.parse(path.read_text())
    docs = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
        and node.body
        and isinstance(node.body[0], ast.Expr)
    }
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and "Telegram" in node.value
        and id(node) not in docs
    ]


def _in_template(path: Path) -> list[str]:
    shown = re.sub(r"\{#.*?#\}", "", path.read_text(), flags=re.S)
    return [line.strip() for line in shown.splitlines() if "Telegram" in line]


def _found() -> dict[str, list[str]]:
    found = {}
    for path in sorted(SRC.rglob("*")):
        if path.suffix in (".py", ".html"):
            says = _in_python(path) if path.suffix == ".py" else _in_template(path)
            if says:
                found[path.relative_to(SRC).as_posix()] = says
    return found


def test_fixed_words_name_telegram_only_where_they_mean_it() -> None:
    new = {name: says for name, says in _found().items() if name not in ABOUT_TELEGRAM}
    assert new == {}, "say 'your chat with Themi', or name the surface it's really on"


def test_the_list_of_exceptions_has_nothing_extra() -> None:
    assert set(ABOUT_TELEGRAM) <= set(_found())
