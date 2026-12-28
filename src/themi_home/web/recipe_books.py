"""RC9: what the Recipes pages list: the cookbooks, a book's sections, a section's recipes,
and what a search finds at each of them. Read from Themi's copy of the docs; nothing here
changes anything."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

from themi.modules import icons
from themi_home.recipe_card import split_amount
from themi_home.recipes import (
    MAIN,
    TRYING,
    Recipe,
    RecipeBook,
    Recipes,
    name_key,
    search,
    stem,
    wanted_words,
)

WEB = "web"  # the place for recipes kept from a page, which are in no doc
BOOKS = "/recipes/book/"
ABOUT_DOC = "The family's own recipes"
ABOUT_OWN = "The recipes you keep in Themi"  # TP11


@dataclass(frozen=True)
class Place:
    """One card on the first page: a recipe book, or the recipes found on the web."""

    key: str
    name: str
    about: str
    tint: str
    icon: str
    recipes: tuple[Recipe, ...]
    doc: str | None = None  # its doc's address
    own: bool = False  # TP11: Themi keeps it itself

    @property
    def sections(self) -> list[str]:
        """Its sections in the doc's order, when it has more than one to choose from."""
        named = list(dict.fromkeys(r.section for r in self.recipes if r.section))
        return named if len(named) > 1 else []

    @property
    def href(self) -> str:
        return BOOKS + self.key

    @property
    def count(self) -> str:
        said = tally(self.recipes)
        return f"{said} in {plural(len(self.sections), 'section')}" if self.sections else said


@dataclass(frozen=True)
class Row:
    recipe: Recipe
    meta: str
    waiting: int = 0  # RC11: its notes to decide


@dataclass(frozen=True)
class Group:
    title: str
    rows: list[Row]


Waiting = dict[int, list[dict[str, Any]]]  # RC11: a recipe's notes to decide, by its id


def recipe_address(recipe_id: int, scale: str = "", at: str = "") -> str:
    """RC11: a recipe's page at that amount, and at a part of it ("step-3")."""
    asked = f"?{urlencode({'scale': scale})}" if scale else ""
    return f"/recipes/{recipe_id}{asked}" + (f"#{at}" if at else "")


def anchor(at: tuple[str, int] | None) -> str:
    """Where on the page a note is: "step-3", "line-1", or with those that have no step."""
    return f"{at[0]}-{at[1] + 1}" if at is not None else "cook-notes"


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def tally(recipes: Iterable[Recipe]) -> str:
    """ "11 recipes and 3 charts"."""
    kinds = [r.is_chart for r in recipes]
    counts = [(kinds.count(False), "recipe"), (kinds.count(True), "chart")]
    return " and ".join(plural(n, word) for n, word in counts if n) or "No recipes yet"


def size(recipe: Recipe) -> str:
    """ "9 ingredients · 3 steps"."""
    if recipe.is_chart:
        return "Chart"
    parts = [(len(recipe.ingredients), "ingredient"), (len(recipe.steps), "step")]
    return " · ".join(plural(n, word) for n, word in parts if n)


def place_of(recipe: Recipe) -> str:
    """The key of the place a recipe is listed under."""
    return WEB if recipe.source == "web" else recipe.book


def places(kept: Recipes) -> list[Place]:
    """Every place with a doc or a recipe, the cookbook first and the web last."""
    everything = kept.all(include_charts=True)
    found = [_book(kept, b, everything) for b in kept.books()]
    web = tuple(r for r in everything if place_of(r) == WEB)
    found.append(
        Place(WEB, "From the web", "Found online, and not saved to a book", "sky", icons.GLOBE, web)
    )
    return [p for p in found if p.doc or p.recipes]


def _book(kept: Recipes, book: RecipeBook, everything: list[Recipe]) -> Place:
    main = ABOUT_OWN if kept.keeps(book.key) else ABOUT_DOC
    name, about, tint, icon = {
        MAIN: (book.title or "The cookbook", main, "coral", icons.KNOWLEDGE),
        TRYING: (book.name, "Not in the cookbook yet", "violet", icons.HEART),
    }.get(
        book.role,
        (book.name, "A recipe book of its own, kept apart from the cookbook", "gold",
         icons.KNOWLEDGE),
    )  # fmt: skip
    doc = f"https://docs.google.com/document/d/{book.doc_id}/edit" if book.doc_id else None
    mine = tuple(r for r in everything if place_of(r) == book.key)
    return Place(book.key, name, about, tint, icon, mine, doc, kept.keeps(book.key))


def whereabouts(kept: Recipes, recipe: Recipe) -> dict[str, Any]:
    """RC10: the place a recipe is in, and its section when that has a page of its own."""
    place = next((p for p in places(kept) if p.key == place_of(recipe)), None)
    section = recipe.section if place is not None and recipe.section in place.sections else ""
    return {"place": place, "section": section, "size": size(recipe)}


def lines_of(recipe: Recipe, shown: list[str]) -> list[dict[str, str]]:
    """RC10: the ingredient lines as they're shown, each with its amount apart (drawn bold)
    and its group's name where a group starts."""
    out: list[dict[str, str]] = []
    last = ""
    for line, text in zip(recipe.ingredients, shown, strict=True):
        amount, rest = split_amount(text)
        if amount and rest.startswith("+ "):  # "1 Tbsp + 1 tsp baking powder"
            more, after = split_amount(rest.removeprefix("+ "))
            amount, rest = (f"{amount} + {more}", after) if more else (amount, rest)
        head = line.group if line.group != last else ""
        out.append({"group": head, "amount": amount, "rest": rest, "text": text})
        last = line.group
    return out


def steps_of(recipe: Recipe) -> list[dict[str, str]]:
    """RC10: the steps, each with its group's name where a group starts."""
    out: list[dict[str, str]] = []
    last = ""
    for step in recipe.steps:
        head = step.group if step.group != last else ""
        out.append({"group": head, "text": step.text, "note": step.note})
        last = step.group
    return out


def in_section(place: Place, section: str) -> list[Recipe]:
    return [r for r in place.recipes if r.section == section]


def section_meta(recipes: list[Recipe]) -> str:
    """ "5 recipes: Alfredo Sauce, Bechamel Sauce and 3 more"."""
    names = ", ".join(r.name for r in recipes[:2])
    more = f" and {len(recipes) - 2} more" if len(recipes) > 2 else ""
    return f"{tally(recipes)}: {names}{more}"


def grouped(
    recipes: Iterable[Recipe], by: Callable[[Recipe], str], waiting: Waiting
) -> list[Group]:
    """Recipes under the heading `by` gives each, in the order they come."""
    groups: dict[str, list[Row]] = {}
    for recipe in recipes:
        groups.setdefault(by(recipe), []).append(
            Row(recipe, size(recipe), len(waiting.get(recipe.id, ())))
        )
    return [Group(title, rows) for title, rows in groups.items()]


def found(
    recipes: Iterable[Recipe], said: str, by: Callable[[Recipe], str], waiting: Waiting
) -> list[Group]:
    """What a search finds, best first, under the same headings. One found by what's in it
    and not by its name says which line that is."""
    words = set(wanted_words(said))
    groups: dict[str, list[Row]] = {}
    for match in search(list(recipes), said):
        line = "" if match.name_hits else _line_with(match.recipe, words)
        meta = f"Has {line}" if line else size(match.recipe)
        groups.setdefault(by(match.recipe), []).append(
            Row(match.recipe, meta, len(waiting.get(match.recipe.id, ())))
        )
    return [Group(title, rows) for title, rows in groups.items()]


def _line_with(recipe: Recipe, words: set[str]) -> str:
    for line in recipe.ingredients:
        if words & {stem(w) for w in name_key(line.text).split()}:
            return line.text
    return ""


def first_page(kept: Recipes, q: str, waiting: Waiting) -> dict[str, Any]:
    """The cookbooks, or what a search through every one of them finds."""
    shown = places(kept)
    names = {p.key: p.name for p in shown}
    everything = [r for p in shown for r in p.recipes]
    total = tally(everything)
    if len(shown) > 1:
        total += f" in {len(shown)} places"
    return {
        "places": shown,
        "decide": [(r, waiting[r.id]) for r in everything if r.id in waiting],
        "total": total,
        "groups": found(everything, q, lambda r: names[place_of(r)], waiting) if q.strip() else [],
    }


def book_page(place: Place, section: str, q: str, waiting: Waiting) -> dict[str, Any]:
    """A book's sections, or the recipes of one of them (or of a book without sections)."""
    inside = in_section(place, section) if section else list(place.recipes)
    sections = [] if section else place.sections
    out: dict[str, Any] = {
        "place": place,
        "section": section,
        "siblings": place.sections if section else [],
        "count": f"{tally(inside)} in {place.name}" if section else place.count,
        "sections": [],
        "looks": [] if section else [r for r in inside if r.needs_look],
    }
    if q.strip():
        by = (lambda r: r.section) if sections else (lambda r: r.subsection)
        return {**out, "groups": found(inside, q, by, waiting), "looks": []}
    if sections:
        listed = []
        for name in sections:
            mine = in_section(place, name)
            notes = sum(len(waiting.get(r.id, ())) for r in mine)
            listed.append((name, section_meta(mine), notes))
        loose = [r for r in inside if not r.section]
        return {
            **out,
            "sections": listed,
            "groups": grouped(loose, lambda r: "Not in a section", waiting),
        }
    return {**out, "groups": grouped(inside, lambda r: r.subsection, waiting)}
