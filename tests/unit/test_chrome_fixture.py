"""The browser tests' own helper: a page that's changing when it's asked something."""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests.fixtures.chrome import ChromeError, Tab, until


class Answers:
    """A DevTools socket that gives these answers, in order."""

    def __init__(self, *answers: dict[str, Any]) -> None:
        self.answers = list(answers)
        self.asked = 0

    async def send(self, text: str) -> None:
        self.asked = json.loads(text)["id"]

    async def recv(self) -> str:
        return json.dumps({"id": self.asked, **self.answers.pop(0)})


LEFT = {"error": {"code": -32000, "message": "Inspected target navigated or closed"}}
LOADED = {"result": {"result": {"value": True}}}


async def test_a_page_left_while_it_was_asked_isnt_loaded_yet() -> None:
    """PR 219's coverage run: Chrome's error was read as an answer (KeyError: 'result')."""
    tab = Tab(Answers(LEFT, LOADED))
    assert await until(lambda: tab.value("document.readyState")) is True


async def test_any_other_error_says_what_it_was() -> None:
    tab = Tab(Answers({"error": {"code": -32601, "message": "no such method"}}))
    with pytest.raises(ChromeError, match="no such method"):
        await until(lambda: tab.value("1"))
