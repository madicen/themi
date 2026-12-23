"""DC14: the household's colours, from the Home module's wall columns or, without it, the
wall's defaults by place."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from themi.accounts import Member
from themi.core.colours import PICTURE, TONES, Colours, default_tones
from themi.standard.day_card import CardEvent, tone_colours


def _member(i: int, name: str) -> Member:
    return SimpleNamespace(id=i, name=name)  # type: ignore[return-value]


class _Services:
    def __init__(self, members: list[Member], source: Any = None) -> None:
        self.store = SimpleNamespace(list_members=lambda: members)
        self.colour_source = source


def test_without_home_everyone_has_the_walls_default_by_place() -> None:
    erin, michael = _member(1, "Erin"), _member(2, "Michael")
    colours = Colours(_Services([erin, michael]))  # type: ignore[arg-type]
    assert (colours.of(erin), colours.of(michael), colours.of(None)) == ("p0", "p1", "family")
    assert not colours.can_choose()


def test_the_chosen_ones_come_from_the_wall() -> None:
    erin = _member(1, "Erin")
    columns = SimpleNamespace(
        layout=lambda members: [SimpleNamespace(key="m1", tone="p5"),
                                SimpleNamespace(key="together", tone="p6")]
    )  # fmt: skip
    colours = Colours(_Services([erin], columns))  # type: ignore[arg-type]
    assert (colours.of(erin), colours.of(None)) == ("p5", "p6")


def test_every_tone_is_drawn_light_and_dark() -> None:
    assert set(PICTURE["light"]) == set(TONES) == set(PICTURE["dark"])
    assert set(default_tones([_member(i, "x") for i in range(9)]).values()) <= set(TONES)


def test_an_events_colour_is_its_tone_and_held_time_stays_grey() -> None:
    from datetime import UTC, datetime

    now = datetime(2026, 12, 22, 9, tzinfo=UTC)
    family = CardEvent("a", "Soccer", now, now, tone="family")
    held = CardEvent("b", "Call the vet", now, now, kind="held", tone="p0")
    assert tone_colours(family, "light") == PICTURE["light"]["family"]
    assert tone_colours(family, "dark") == PICTURE["dark"]["family"]
    assert tone_colours(held, "light")[0] == "#9AA0A6"
