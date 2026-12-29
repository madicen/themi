"""IN20b1, IN20b2: Themi's words and buttons as Discord takes them."""

from __future__ import annotations

import pytest

from themi.channels.discord_words import (
    CONTENT_LIMIT,
    EMBED_LIMIT,
    body,
    button_components,
    escape,
    parts,
    plain,
)
from themi.channels.events import Button


@pytest.mark.parametrize(
    ("said", "sent"),
    [
        ("2 * 3 * 4", r"2 \* 3 \* 4"),
        ("snake_case and ~this~", r"snake\_case and \~this\~"),
        ("1. Milk\n- Eggs\n# 4", "1\\. Milk\n\\- Eggs\n\\# 4"),
        ("> not a quote", r"\> not a quote"),
        ("<@123> [a](b)", r"\<@123> \[a](b)"),
        ("see https://a.test/x_y_z*1 now_", r"see https://a.test/x_y_z*1 now\_"),
        ("https://a.test/x\n- next", "https://a.test/x\n\\- next"),
        ("https://a.test/x - y", "https://a.test/x - y"),
    ],
)
def test_words_stay_as_written(said: str, sent: str) -> None:
    assert escape(said) == sent


def test_what_people_write_comes_as_words() -> None:
    assert plain("<@9001> what's on <#55> today?") == "what's on today?"
    assert plain("nice <:thumb:123> </pause:77>") == "nice :thumb: /pause"
    assert plain("<https://a.test/x>") == "https://a.test/x"


def test_long_text_goes_in_an_embed_then_in_several() -> None:
    short, long = "a" * CONTENT_LIMIT, "a" * (CONTENT_LIMIT + 1)
    assert body(short)["content"] == short and body(short)["embeds"] == []
    assert body(long)["content"] == "" and body(long)["embeds"] == [{"description": long}]
    lines = "\n".join(f"line {i}" for i in range(1500))
    split = parts(lines)
    assert len(split) > 1 and all(len(p) <= EMBED_LIMIT for p in split)
    assert "\n".join(split) == lines


def test_a_split_never_comes_between_an_escape_and_its_character() -> None:
    split = parts("*" * EMBED_LIMIT)
    assert "".join(split) == r"\*" * EMBED_LIMIT
    assert all(len(p) % 2 == 0 for p in split)


def test_nothing_themi_says_pings_anyone() -> None:
    assert body("@everyone")["allowed_mentions"] == {"parse": []}


def test_buttons_go_in_rows_and_more_than_fit_are_packed() -> None:
    link = Button("Open", "", url="https://a.test")
    made = button_components([Button("Yes", "k"), link], ["token", None])
    assert made == [
        {
            "type": 1,
            "components": [
                {"type": 2, "label": "Yes", "style": 2, "custom_id": "token"},
                {"type": 2, "label": "Open", "style": 5, "url": "https://a.test"},
            ],
        }
    ]
    many = [Button(f"Choice number {i}", "k") for i in range(12)]
    rows = button_components(many, [f"t{i}" for i in range(12)])
    assert [len(r["components"]) for r in rows] == [5, 5, 2]
    ten = button_components(many[:10], [f"t{i}" for i in range(10)])
    assert [len(r["components"]) for r in ten] == [2] * 5
