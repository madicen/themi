"""TP11: a cookbook Themi keeps itself, with no Google Doc.

Its recipes are rows of `recipes` like a Doc's (source `doc`, the cookbook's own), with keys
that start "own:", so everything that finds, cooks and shops for the cookbook's recipes does
the same with these. Only writing differs: here there's no Doc to write to or read again.

A recipe has one home. A book with a Doc is the Doc's; `keep_here` moves every book into
Themi, once, and leaves the Docs as they are.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from themi import clock
from themi.localtime import to_utc_iso
from themi_home import cookbook as book
from themi_home.cookbook import Line, ParsedRecipe
from themi_home.recipes import COOKBOOK, MAIN_ID, OWN_KEY, Recipe

if TYPE_CHECKING:
    from themi_home.recipes import Recipes

MAX_TEXT = 40_000
MOST_LINES = 300
GROUP_LINE = re.compile(r"^(?P<name>[^:]{1,40}):$")
NAME_PROMPT = "Give the recipe a name."
EMPTY_PROMPT = "A recipe needs at least one ingredient and one step."


class NotReady(Exception):
    """What the form still needs, in words for the page."""


@dataclass(frozen=True)
class Form:
    """A recipe as it's typed and checked: one ingredient or step to a line, and a line that
    ends with a colon ("Sauce:") names the ones after it."""

    name: str = ""
    section: str = ""
    makes: str = ""
    ingredients: str = ""
    steps: str = ""
    notes: str = ""
    source: str = ""


# ----- text to a recipe, and back ------------------------------------------------------------


def _lines(text: str) -> list[str]:
    return [line for raw in text.splitlines() if (line := book.clean_text(raw))][:MOST_LINES]


def read_text(text: str) -> Form:
    """Pasted words as a form to check. With headings ("Ingredients", "Method") each line goes
    under its own; without, lines with an amount are ingredients and what follows is steps.
    Nothing is made up or left out: a line that fits nowhere is a note."""
    lines = _lines(text[:MAX_TEXT])
    if not lines:
        return Form()
    name, *rest = lines
    headed = any(book.part_named(line) for line in rest)
    part: str = "notes"
    parts: dict[str, list[str]] = {"notes": [], "ingredients": [], "instructions": []}
    source = makes = ""
    for line in rest:
        word = book.part_named(line)
        if word is not None:
            part = word
            continue
        if book.SOURCE.match(line):
            source = book.SOURCE.sub("", line)
            continue
        if not makes and (found := book.YIELD.search(line)) and len(line) < 40:
            makes = found.group(1) or found.group(2)
            continue
        if book.plain_text(line).lower() in book.NOTE_GROUPS:
            part = "notes"
            continue
        if not headed and part != "instructions":
            amount = book.INGREDIENT_LINE.match(book.BULLET.sub("", line))
            if amount or (parts["ingredients"] and GROUP_LINE.match(line)):
                part = "ingredients"
            elif parts["ingredients"]:
                part = "instructions"
        if part == "ingredients":
            line = book.BULLET.sub("", line)
        elif part == "instructions":
            line = book.NUMBERING.sub("", book.BULLET.sub("", line))
        parts[part].append(line)
    return Form(
        name=book.plain_text(name)[:100],
        makes=makes,
        ingredients="\n".join(parts["ingredients"]),
        steps="\n".join(parts["instructions"]),
        notes="\n".join(parts["notes"]),
        source=source,
    )


def _grouped(lines: tuple[Line, ...]) -> str:
    out: list[str] = []
    group = ""
    for line in lines:
        if line.group != group:
            if line.group:
                out.append(f"{line.group}:")
            group = line.group
        out.append(line.text)
        if line.note:
            out.append(f"*{line.note}")
    return "\n".join(out)


def as_form(recipe: Recipe) -> Form:
    return Form(
        name=recipe.name,
        section=recipe.section,
        makes=str(recipe.makes or ""),
        ingredients=_grouped(recipe.ingredients),
        steps=_grouped(recipe.steps),
        notes="\n".join(recipe.notes),
        source=recipe.source_text,
    )


def _parsed(text: str) -> list[Line]:
    """The lines, with their groups; a line that starts with * is a note on the one before."""
    out: list[Line] = []
    group = ""
    for line in _lines(text):
        named = GROUP_LINE.match(line)
        if named:
            group = named["name"].strip()
        elif line.startswith("*") and out:
            note = line.strip("* ")
            out[-1] = replace(out[-1], note=f"{out[-1].note} {note}".strip())
        else:
            out.append(Line(line, group))
    return out


def as_recipe(form: Form) -> ParsedRecipe:
    """The checked form as a recipe; NotReady with what it still needs."""
    name = " ".join(form.name.split())[:100]
    if not name:
        raise NotReady(NAME_PROMPT)
    recipe = ParsedRecipe(
        "",
        name,
        " ".join(form.section.split())[:60],
        ingredients=_parsed(form.ingredients),
        steps=[replace(s, text=book.NUMBERING.sub("", s.text)) for s in _parsed(form.steps)],
        notes=_lines(form.notes),
        source=" ".join(form.source.split())[:300],
    )
    if not recipe.ingredients or not recipe.steps:
        raise NotReady(EMPTY_PROMPT)
    makes = form.makes.strip()
    recipe.yield_count = int(makes) if makes.isdigit() and 0 < int(makes) <= 999 else None
    return recipe


# ----- the book ------------------------------------------------------------------------------


class OwnCookbook:
    def __init__(self, recipes: Recipes) -> None:
        self.recipes = recipes
        self.db = recipes.db

    def add(self, recipe: ParsedRecipe, which: str = COOKBOOK) -> int:
        """A new recipe in the book, which is Themi's own from now if it had no Doc."""
        now = to_utc_iso(clock.now())
        with self.db.transaction():
            self.db.execute("UPDATE recipe_books SET own = 1 WHERE key = ?", (which,))
            recipe_id = self.db.execute(
                "INSERT INTO recipes (key, source, name, created_at, updated_at) "
                "VALUES (?, 'doc', ?, ?, ?)",
                (f"{OWN_KEY}new", recipe.name, now, now),
            )
            self._write(recipe_id, recipe, which)
        return recipe_id

    def take(self, recipe_id: int, recipe: ParsedRecipe, which: str) -> None:
        """A web recipe, or one from another book, becomes this book's: the same row, so what
        was cooked and noted stays with it."""
        with self.db.transaction():
            self.db.execute("UPDATE recipe_books SET own = 1 WHERE key = ?", (which,))
            self._write(recipe_id, recipe, which)

    def change(self, kept: Recipe, recipe: ParsedRecipe) -> None:
        self._write(kept.id, recipe, kept.book)

    def _write(self, recipe_id: int, recipe: ParsedRecipe, which: str) -> None:
        book_id = self.recipes.book(which).id
        last = self.db.scalar(
            "SELECT MAX(position) FROM recipes WHERE IFNULL(book_id, ?) = ? AND id != ? "
            "AND source = 'doc'",
            (MAIN_ID, book_id, recipe_id),
        )
        self.db.execute(
            "UPDATE recipes SET key = CASE WHEN key LIKE ? AND key != ? THEN key ELSE ? END, "
            "position = CASE WHEN source = 'doc' AND book_id = ? THEN position ELSE ? END, "
            "source = 'doc', book_id = ?, section = ?, subsection = '', name = ?, "
            "ingredients = ?, steps = ?, notes = ?, source_text = ?, yield_count = ?, "
            "yield_said = NULL, needs_look = '', words = ?, hash = '', removed_at = NULL, "
            "updated_at = ? WHERE id = ?",
            (
                f"{OWN_KEY}%", f"{OWN_KEY}new", f"{OWN_KEY}{recipe_id}",
                book_id, int(last if last is not None else -1) + 1,
                book_id, recipe.section, recipe.name,
                book.lines_json(recipe.ingredients), book.lines_json(recipe.steps),
                json.dumps(recipe.notes), recipe.source, recipe.yield_count,
                words_of(recipe), to_utc_iso(clock.now()), recipe_id,
            ),
        )  # fmt: skip

    def remove(self, recipe: Recipe) -> None:
        """Out of the book, as when one leaves a Doc: kept, so what was cooked still names it."""
        now = to_utc_iso(clock.now())
        self.db.execute(
            "UPDATE recipes SET removed_at = ?, updated_at = ? WHERE id = ?", (now, now, recipe.id)
        )

    def put_back(self, recipe: Recipe) -> None:
        self.db.execute(
            "UPDATE recipes SET removed_at = NULL, updated_at = ? WHERE id = ?",
            (to_utc_iso(clock.now()), recipe.id),
        )

    def keep_here(self) -> int:
        """Every book that's a Google Doc becomes Themi's own, with the recipes as they were
        last read. The Docs aren't touched, only no longer read. Returns how many came."""
        with self.db.transaction():
            books = [b.id for b in self.recipes.books() if b.doc_id]
            count = 0
            for book_id in books:
                # The Doc's key stays behind the new one: the same Doc chosen again finds it
                count += self.db.update(
                    "UPDATE recipes SET key = ? || id || ':' || key WHERE source = 'doc' "
                    "AND removed_at IS NULL AND key NOT LIKE ? AND IFNULL(book_id, ?) = ?",
                    (OWN_KEY, f"{OWN_KEY}%", MAIN_ID, book_id),
                )
                self.db.execute(
                    "UPDATE recipe_books SET own = 1, doc_id = NULL, account_id = NULL, "
                    "version = NULL, revision = NULL, problem = NULL, updated_at = ? "
                    "WHERE id = ?",
                    (to_utc_iso(clock.now()), book_id),
                )
        return count

    def export(self) -> str:
        """Every book Themi keeps, as one plain file that reads well anywhere (Markdown)."""
        marks = {book.RECIPE_STYLE: "### ", book.PART_STYLE: "#### ", book.GROUP_STYLE: "##### "}
        out: list[str] = []
        everything = self.recipes.all(include_charts=True)
        for each in self.recipes.books():
            mine = [r for r in everything if r.own and r.book == each.key]
            if not mine:
                continue
            title = each.title or each.name
            out.append(f"# {title[:1].upper()}{title[1:]}\n")
            section = ""
            for recipe in sorted(mine, key=lambda r: r.section.lower()):
                if recipe.section and recipe.section != section:
                    section = recipe.section
                    out.append(f"## {section}\n")
                if recipe.is_chart:
                    out.append(f"### {recipe.name}\n")
                    head, *rows = recipe.chart or ((),)
                    out += [_row(head), _row(["---"] * len(head)), *map(_row, rows), ""]
                    out += [*recipe.notes, ""] if recipe.notes else []
                    continue
                if recipe.makes:
                    recipe = replace(recipe, notes=(f"Makes {recipe.makes}", *recipe.notes))
                ordered = 0
                part = ""
                for text, style in book.entry_text(
                    recipe.name, list(recipe.ingredients), list(recipe.steps),
                    list(recipe.notes), recipe.source_text,
                )[:-1]:  # fmt: skip
                    if style in marks:
                        part = text if style == book.PART_STYLE else part
                        out.append(f"\n{marks[style]}{text}\n")
                    elif part == "Ingredients":
                        out.append(f"- {text}")
                    elif ordered < len(recipe.steps) and text == recipe.steps[ordered].text:
                        ordered += 1
                        out.append(f"{ordered}. {text}")
                    else:
                        out.append(f"\n{text}")
                out.append("")
        return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() + "\n"


def _row(cells: Iterable[str]) -> str:
    return "| " + " | ".join(str(c).replace("|", "/") for c in cells) + " |"


def words_of(recipe: ParsedRecipe) -> str:
    return "\n".join([*(i.text for i in recipe.ingredients), *recipe.notes])
