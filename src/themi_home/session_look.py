"""How a session screen looks: the words' size and the theme, shared by the cook screen (CK7)
and the body double's page (BD6a). Each keeps its own settings; these are what they may be."""

from __future__ import annotations

TEXT_SIZES = (80, 90, 100, 120, 140, 170, 200)  # CK7: A- and A+ step through these
TEXT_SIZE_CHOICES = {size: f"{size}%" for size in TEXT_SIZES}
THEME_CHOICES = {
    "auto": "As the device",
    "light": "Light",
    "dark": "Dark",
    "kitchen": "Kitchen (high contrast)",
}
THEMES = tuple(THEME_CHOICES)


def next_size(now: int, way: str) -> int:
    """The size one step "up" or "down" from `now`, staying within them."""
    at = min(range(len(TEXT_SIZES)), key=lambda i: abs(TEXT_SIZES[i] - now))
    return TEXT_SIZES[min(len(TEXT_SIZES) - 1, at + 1) if way == "up" else max(0, at - 1)]


def checked_size(value: int) -> int:
    if not TEXT_SIZES[0] <= value <= TEXT_SIZES[-1]:
        raise ValueError("the text size is between 80% and 200%")
    return value


def checked_theme(value: str) -> str:
    if value not in THEMES:
        raise ValueError("the looks are auto, light, dark and kitchen")
    return value
