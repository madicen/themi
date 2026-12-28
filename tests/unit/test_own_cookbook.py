"""TP11: typed and pasted recipes, read into a form to check and kept as they're written."""

from __future__ import annotations

import pytest

from themi_home.own_cookbook import Form, NotReady, as_form, as_recipe, read_text

HEADED = """Lentil Soup
Serves 4
Ingredients:
- 1 cup red lentils
- 2 carrots
For the top:
- parsley
Method
1. Fry the carrots.
2) Add the lentils and simmer for 20 minutes.
Notes
Freezes well.
Source: Grandma
"""
BARE = """Pancakes
A Sunday favourite.
2 cups flour
1½ cups milk
Mix it all.
Fry on both sides for 2 minutes.
"""


def test_a_pasted_recipe_with_headings() -> None:
    form = read_text(HEADED)
    assert form == Form(
        name="Lentil Soup",
        makes="4",
        ingredients="1 cup red lentils\n2 carrots\nFor the top:\nparsley",
        steps="Fry the carrots.\nAdd the lentils and simmer for 20 minutes.",
        notes="Freezes well.",
        source="Grandma",
    )
    recipe = as_recipe(form)
    assert [(i.text, i.group) for i in recipe.ingredients][-1] == ("parsley", "For the top")
    assert recipe.yield_count == 4


def test_a_pasted_recipe_with_no_headings_is_split_by_its_amounts() -> None:
    form = read_text(BARE)
    assert form.ingredients == "2 cups flour\n1½ cups milk"
    assert form.steps == "Mix it all.\nFry on both sides for 2 minutes."
    assert form.notes == "A Sunday favourite."  # nothing pasted is left out


def test_words_that_arent_a_recipe_still_come_through_to_check() -> None:
    form = read_text("Dinner ideas\nsomething with beans")
    assert form.notes == "something with beans" and not form.ingredients
    with pytest.raises(NotReady, match="at least one ingredient"):
        as_recipe(form)
    with pytest.raises(NotReady, match="name"):
        as_recipe(Form(ingredients="1 egg", steps="Boil it."))
    assert read_text("  \n") == Form()


def test_a_steps_own_note_and_groups_survive_an_edit() -> None:
    from types import SimpleNamespace

    typed = Form(
        name="Pie", ingredients="1 cup flour\nFilling:\n2 apples",
        steps="Roll it out.\n*Keep it cold\nBake for 40 minutes.",
    )  # fmt: skip
    recipe = as_recipe(typed)
    assert recipe.steps[0].note == "Keep it cold"
    kept = SimpleNamespace(
        name=recipe.name, section="", makes=None, ingredients=tuple(recipe.ingredients),
        steps=tuple(recipe.steps), notes=(), source_text="",
    )  # fmt: skip
    assert as_form(kept) == typed  # type: ignore[arg-type]
