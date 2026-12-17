"""MP8: each group's colour and each module's icon, which the Modules, More and Settings pages
share."""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path
from typing import get_args

import pytest

import themi.web
from themi.config import available_modules
from themi.modules import Module, icons
from themi.modules.groups import OTHER, Tint, group_of, icon_of, known_groups, members

CSS = (Path(themi.web.__file__).parent / "static" / "themi.css").read_text(encoding="utf-8")
RULE = re.compile(
    r"\.tint-(\w+) \{ --tile: oklch\((\S+) (\S+) (\S+)\);"
    r" --tile-icon: oklch\((\S+) (\S+) (\S+)\); \}"
)
LIGHT, DARK = 0, 1


def test_every_group_has_a_colour_and_an_icon_of_its_own() -> None:
    groups = known_groups(available_modules().values())
    assert len({g.tint for g in groups}) == len(groups)
    assert [g.id for g in groups if g.icon == OTHER.icon] == []


def test_every_module_has_an_icon_no_other_in_its_group_has() -> None:
    known = available_modules()
    assert [n for n, c in known.items() if not c.icon] == []
    for group in known_groups(known.values()):
        used = Counter(known[n].icon for n in members(group, known))
        twice = [n for n in members(group, known) if used[known[n].icon] > 1]
        assert twice == [], group.title


def test_a_module_with_no_icon_has_its_groups() -> None:
    class Loose(Module):
        name = "loose"

    assert icon_of(Loose) == group_of(Loose).icon == icons.MODULES


def rules() -> dict[str, list[tuple[float, ...]]]:
    found: dict[str, list[tuple[float, ...]]] = {}
    for name, *numbers in RULE.findall(CSS):
        found.setdefault(name, []).append(tuple(float(n) for n in numbers))
    return found


def luminance(lightness: float, chroma: float, hue: float) -> float:
    """WCAG's relative luminance of an oklch colour."""
    a, b = (chroma * f(math.radians(hue)) for f in (math.cos, math.sin))
    long = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
    medium = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
    short = (lightness - 0.0894841775 * a - 1.2914855480 * b) ** 3
    red = 4.0767416621 * long - 3.3077115913 * medium + 0.2309699292 * short
    green = -1.2684380046 * long + 2.6097574011 * medium - 0.3413193965 * short
    blue = -0.0041960863 * long - 0.7034186147 * medium + 1.7076147010 * short
    return sum(
        w * min(max(c, 0), 1)
        for w, c in zip((0.2126, 0.7152, 0.0722), (red, green, blue), strict=True)
    )


def test_every_colour_is_in_the_stylesheet() -> None:
    assert set(rules()) == set(get_args(Tint))
    assert {len(both) for both in rules().values()} == {2}
    assert ".tint-own {" in CSS


@pytest.mark.parametrize("tint", get_args(Tint))
@pytest.mark.parametrize("look", [LIGHT, DARK])
def test_an_icon_stands_out_on_its_tile(tint: str, look: int) -> None:
    numbers = rules()[tint][look]
    one, other = sorted((luminance(*numbers[:3]), luminance(*numbers[3:])))
    assert (other + 0.05) / (one + 0.05) >= 3
