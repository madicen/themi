"""F101m: first names a transcriber takes for one another, as they sound the same or nearly so
in American speech. A household's own name is told to it with these beside it ("Erin", not
"Aaron"), and one that still comes back as another is put right (`themi.core.heard_names`)."""

from __future__ import annotations

GROUPS: tuple[tuple[str, ...], ...] = (
    ("Erin", "Aaron", "Aron", "Arron", "Eryn", "Aeryn"),  # words-ok: names that sound alike
    ("Alan", "Allan", "Allen"),
    ("Allison", "Alison", "Alyson"),
    ("Ann", "Anne"),
    ("Brian", "Bryan"),
    ("Caitlin", "Kaitlyn", "Katelyn", "Caitlyn"),
    ("Carl", "Karl"),
    ("Catherine", "Katherine", "Kathryn"),
    ("Cathy", "Kathy"),
    ("Claire", "Clare"),
    ("Cora", "Kora"),
    ("Dawn", "Don"),
    ("Elliot", "Eliot", "Elliott"),
    ("Eric", "Erik", "Erick"),
    ("Geoff", "Jeff"),
    ("Hannah", "Hanna"),
    ("Jon", "John"),
    ("Kristen", "Kristin"),
    ("Lindsay", "Lindsey"),
    ("Marc", "Mark"),
    ("Mary", "Merry", "Mari"),
    ("Megan", "Meghan"),
    ("Michael", "Micheal"),  # words-ok
    ("Nicholas", "Nicolas"),
    ("Phillip", "Philip"),
    ("Rachel", "Rachael"),
    ("Sara", "Sarah"),
    ("Sean", "Shawn", "Shaun"),
    ("Stephen", "Steven"),
    ("Theresa", "Teresa"),
    ("Zoe", "Zoey"),
)


def alikes(name: str) -> tuple[str, ...]:
    """The other names this one is taken for."""
    key = name.casefold()
    group = next((g for g in GROUPS if key in (n.casefold() for n in g)), ())
    return tuple(n for n in group if n.casefold() != key)


__all__ = ["GROUPS", "alikes"]
