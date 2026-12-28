"""HH1: the persona says how people talk with this Themi, never Telegram by default."""

from __future__ import annotations

from typing import Any

import pytest

from themi.channels.channel_set import ChannelSet
from themi.config import load_template


class Surface:
    handler: Any = None


@pytest.mark.parametrize(
    ("names", "words"),
    [
        ((), "in chat"),
        (("telegram",), "over Telegram"),
        (("web_chat",), "over its website's chat"),
        (("slack",), "over Slack"),
        (("slack", "web_chat", "wall"), "over Slack, its website's chat and a screen at home"),
    ],
)
def test_the_surfaces_in_words(names: tuple[str, ...], words: str) -> None:
    channels = ChannelSet()
    for name in names:
        channels.add(name, Surface())  # type: ignore[arg-type]
    assert channels.in_words() == words


@pytest.mark.parametrize("template", ["family", "empty"])
def test_no_template_names_telegram(template: str) -> None:
    persona = load_template(template).persona
    assert "{surfaces}" in persona and "Telegram" not in persona
