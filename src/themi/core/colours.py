"""DC14: the household's colours. One person has one colour everywhere: the wall's column,
the morning picture, the website (WS2, WS9, WS11).

The colours are chosen on Wall frames (and on Family, WS11), and kept by the Home module's
`WallColumns`, which it provides; the core never reads that table. Without Home, everyone has
the wall's default colour by their place in the household, Together the family's purple, so
a picture looks the same as on a wall nobody has chosen colours for.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Protocol

from themi.accounts import Member

if TYPE_CHECKING:
    from themi.core.services import Services

TOGETHER = "together"  # Together's key, as its column has it
TOGETHER_TONE = "family"

# The tone classes (wall.css's `.tone-*`), by the name the family picks. The first five are
# the ones the wall always had.
TONES: dict[str, str] = {
    "p0": "Green",
    "p1": "Rose",
    "p2": "Blue",
    "p3": "Amber",
    "family": "Purple",
    "p4": "Teal",
    "p5": "Plum",
    "p6": "Slate",
}
DEFAULT_TONES = ("p0", "p1", "p2", "p3", "p4", "p5", "p6")  # F77b: all seven, then round again

# Each tone as drawn: its colour and a light tint behind it, light and dark (wall.css's
# `--pN` and `--pN-tint`; the tints in light are a touch stronger, for a picture on a phone).
PICTURE: dict[str, dict[str, tuple[str, str]]] = {
    "light": {
        "p0": ("#3F6A2C", "#E4EEDD"),
        "p1": ("#96384F", "#F5E2E7"),
        "p2": ("#2F5F8A", "#E0EAF4"),
        "p3": ("#8A5A12", "#F4EAD9"),
        "family": ("#54409A", "#EAE5F7"),
        "p4": ("#1F6B6B", "#DCEFEE"),
        "p5": ("#7A3474", "#F2E1F0"),
        "p6": ("#4A5566", "#E4E8EE"),
    },
    "dark": {
        "p0": ("#93C47D", "#26331F"),
        "p1": ("#EE9AB0", "#3D2229"),
        "p2": ("#8FBBE6", "#1F2E3D"),
        "p3": ("#E0B26A", "#3A2E1B"),
        "family": ("#B9A8F0", "#2D2645"),
        "p4": ("#7FCFC8", "#1D3533"),
        "p5": ("#E49BDC", "#3A2237"),
        "p6": ("#B4C0D2", "#2A3039"),
    },
}


class Place(Protocol):
    @property
    def key(self) -> str: ...
    @property
    def tone(self) -> str: ...


class ColourSource(Protocol):
    """Where the chosen colours are kept: the Home module's `WallColumns`."""

    def layout(self, members: Sequence[Member]) -> Sequence[Place]: ...

    def save(
        self, by: Member, members: Sequence[Member], order: Sequence[str], tones: Mapping[str, str]
    ) -> None: ...


def key_of(member: Member) -> str:
    return f"m{member.id}"


def default_tones(members: Sequence[Member]) -> dict[str, str]:
    """Each person's colour by their place in the household, and Together's."""
    tones = {key_of(m): DEFAULT_TONES[i % len(DEFAULT_TONES)] for i, m in enumerate(members)}
    tones[TOGETHER] = TOGETHER_TONE
    return tones


class Colours:
    """Whose colour is whose, for anything that draws a person (`colours(services)`)."""

    def __init__(self, services: Services) -> None:
        self.services = services
        self._tones: dict[str, str] | None = None

    def tones(self) -> dict[str, str]:
        """`m3` -> "p1", and `together` -> "family": as chosen, else the defaults."""
        if self._tones is None:
            members = self.services.store.list_members()
            columns = self.services.colour_source
            if columns is None:
                self._tones = default_tones(members)
            else:
                self._tones = {p.key: p.tone for p in columns.layout(members)}
        return self._tones

    def of(self, member: Member | None) -> str:
        """A person's tone; None is Together (the family's calendars)."""
        tones = self.tones()
        if member is None:
            return tones.get(TOGETHER, TOGETHER_TONE)
        return tones.get(key_of(member), DEFAULT_TONES[0])

    def of_id(self, member_id: int | None) -> str:
        tones = self.tones()
        if member_id is None:
            return tones.get(TOGETHER, TOGETHER_TONE)
        return tones.get(f"m{member_id}", DEFAULT_TONES[0])

    def can_choose(self) -> bool:
        """Whether colours can be chosen here (the Wall module keeps them)."""
        return self.services.colour_source is not None

    def choose(self, by: Member, chosen: dict[str, str]) -> None:
        """Keep new colours (key -> tone) and the wall's order as it is. Only with Home."""
        columns = self.services.colour_source
        if columns is None:
            raise ValueError("Colours are chosen with the wall (the Wall module).")
        members = self.services.store.list_members()
        order = [p.key for p in columns.layout(members)]
        tones = {p.key: p.tone for p in columns.layout(members)}
        tones.update(chosen)
        columns.save(by, members, order, tones)
        self._tones = None


def colours(services: Services) -> Colours:
    return Colours(services)
