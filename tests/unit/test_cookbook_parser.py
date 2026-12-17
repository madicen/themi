"""RC1a: the cookbook doc's structure, parsed into recipes."""

from __future__ import annotations

from tests.fixtures.cookbook import (
    BEAN_DIP,
    BIRYANI,
    PARMESAN,
    ROASTED,
    TITLE,
    UBE,
    document,
    recipe,
)
from themi_home import cookbook as book
from themi_home.cookbook import Line


def parse(blocks: list | None = None) -> book.Cookbook:
    return book.parse(document(blocks))


def named(cookbook: book.Cookbook, name: str) -> book.ParsedRecipe:
    return next(r for r in cookbook.recipes if r.name == name)


def test_the_whole_fixture() -> None:
    cookbook = parse()
    names = [r.name for r in cookbook.recipes]
    assert names[:5] == [
        "Alfredo Sauce",
        "Silken Tofu Ranch Dressing",
        "Bean Dip",
        "Bechamel Sauce",
        "Simple Parmesan",
    ]
    assert names.count("Chocolate Peanut Butter Bars") == 2  # both kept
    assert cookbook.title == TITLE and cookbook.revision == "rev1"
    assert [s for s, _ in cookbook.sections] == [
        "Ingredients", "Breakfast", "Entrees", "Desserts", "Sides", "Snacks", "References",
    ]  # fmt: skip
    assert len({r.key for r in cookbook.recipes}) == len(cookbook.recipes)


def test_a_regular_recipe() -> None:
    alfredo = named(parse(), "Alfredo Sauce")
    assert alfredo.section == "Ingredients" and alfredo.subsection == "Sauces, Dressings & Dips"
    assert alfredo.ingredients[0] == Line(
        "1 Cup cashews, soaked in water for at least 10 minutes (130g)"
    )
    assert len(alfredo.ingredients) == 9 and len(alfredo.steps) == 3
    assert alfredo.notes == [
        "Recipe Notes: This sauce is super yummy served over cooked whole wheat or whole grain "
        "pasta and topped with steamed broccoli and roasted cherry tomatoes,"
    ]
    assert alfredo.source == "Molly Patrick of Clean Food Dirty Girl"
    assert alfredo.needs_look == [] and alfredo.kind == "recipe"
    assert alfredo.key.startswith("h.")


def test_part_names_typed_as_text() -> None:
    for blocks, steps in ((BEAN_DIP, 1), (UBE, 2)):
        parsed = parse([("H1", "Appetizers"), *blocks]).recipes[0]
        assert parsed.steps and len(parsed.steps) == steps
        assert "Ingredients" not in [i.text for i in parsed.ingredients]
        assert parsed.needs_look == ["headings typed as text"]
    dip = parse(BEAN_DIP).recipes[0]
    assert dip.ingredients[-2].text == "Optional: homemade plant cheese"


def test_ingredients_twice_means_the_steps() -> None:
    biryani = parse(BIRYANI).recipes[0]
    assert biryani.ingredients[0] == Line("6-7 Shallots OR 1/2 medium sized onion", "Masala Paste")
    assert biryani.steps[0].text.startswith("Make a paste in a food processor")
    assert len(biryani.steps) == 4
    assert biryani.needs_look == ["two Ingredients headings"]


def test_groups_and_hand_numbering() -> None:
    parmesan = parse(PARMESAN).recipes[0]
    assert {i.group for i in parmesan.ingredients} == {"Wet", "Dry"}
    assert parmesan.steps[0].text.startswith("Combine the melted coconut oil")
    assert parmesan.steps[2].text == "Store in a tupperware and let set in the fridge."


def test_a_table_is_a_chart() -> None:
    roasted = parse(ROASTED).recipes[0]
    assert roasted.kind == "chart" and roasted.needs_look == []
    assert roasted.chart[0] == ["Vegetable", "Temp", "Time", "Prep", "Seasonings"]
    assert book.chart_text(roasted).splitlines()[1] == (
        "Broccoli: Temp 400, Time 20 min, Prep Cut to florets, Seasonings Oil, salt, pepper"
    )


def test_references_are_charts_in_that_section() -> None:
    cookbook = parse()
    grains = named(cookbook, "Instant Pot Grains Timings")
    assert grains.kind == "chart" and grains.is_reference
    assert grains.chart[2] == ["Brown Rice", "1:1", "15m", "5m"]


def test_missing_parts_are_kept_and_flagged() -> None:
    parsed = parse([("H4", "Toast"), ("P", "Bread")]).recipes[0]
    assert parsed.ingredients == [Line("Bread")]
    assert "no steps found" in parsed.needs_look
    assert "no Ingredients heading" in parsed.needs_look


def test_a_horizontal_rule_or_dashes_end_a_recipe() -> None:
    blocks = [*recipe("A", ["1 egg"], ["Fry."]), ("P", "stray words"), ("HR",)]
    cookbook = parse(blocks)
    assert len(cookbook.recipes) == 1 and cookbook.recipes[0].notes == []


def test_soft_line_breaks_split_lines() -> None:
    blocks = [("H4", "Tea"), ("H5", "Ingredients"), ("P", "1 tea bag\u000b1 Cup water"),
              ("H5", "Instructions"), ("P", "Steep.")]  # fmt: skip
    assert [i.text for i in parse(blocks).recipes[0].ingredients] == ["1 tea bag", "1 Cup water"]


def test_yield_when_written() -> None:
    blocks = recipe("Hot Dogs", ["1 Cup gluten"], ["Pan fry. Makes 12 jumbo dogs or 16 regular."])
    assert parse(blocks).recipes[0].yield_count == 12
    assert named(parse(), "Alfredo Sauce").yield_count is None


def test_the_content_hash_changes_with_the_words_only() -> None:
    first = parse().recipes[0]
    again = parse().recipes[0]
    again.position = 9
    assert first.content_hash() == again.content_hash()
    again.steps.append(Line("Enjoy."))
    assert first.content_hash() != again.content_hash()


def test_where_a_new_entry_goes() -> None:
    cookbook = parse()
    starts = dict(cookbook.sections)
    assert book.insert_at(cookbook, "Entrees") == starts["Desserts"]
    assert book.insert_at(cookbook, "references") == cookbook.end - 1
    assert book.insert_at(cookbook, "No such section") == cookbook.end - 1


def test_bug_321_a_new_one_in_a_book_of_its_own_goes_at_the_top() -> None:
    """F76b: unsorted entries, then Sorted Vegan Recipes, then Rejects: a new one to try goes
    before the first section's heading, never at the end under Rejects."""
    roast = recipe("Harissa Roast Tomatoes", ["4 tomatoes"], ["Roast."])
    trying = parse([
        *recipe("Snowy Cookie", ["1 cup sugar"], ["Bake."]),
        ("H1", "Sorted Vegan Recipes"), *roast, ("H1", "Rejects"), *recipe("Nope", ["x"], ["y"]),
    ])  # fmt: skip
    starts = dict(trying.sections)
    assert book.insert_at(trying, "", top=True) == starts["Sorted Vegan Recipes"]
    assert book.insert_at(trying, "") == trying.end - 1  # the cookbook's way, unchanged
    only_sections = parse([("H1", "Sorted Vegan Recipes"), *roast, ("H1", "Rejects")])
    assert (
        book.insert_at(only_sections, "", top=True)
        == dict(only_sections.sections)["Sorted Vegan Recipes"]
    )
    none = parse(roast)
    assert book.insert_at(none, "", top=True) == none.end - 1
    assert [book.left_out(s) for s in ("Rejects", "Didn\u2019t work", "Sorted Vegan Recipes")] == [
        True, True, False,
    ]  # fmt: skip


def test_entry_requests_style_every_paragraph() -> None:
    paragraphs = book.entry_text(
        "Toast", [Line("1 slice bread")], [Line("Toast it.")], [], "example.com (https://x)"
    )
    assert paragraphs == [
        ("Toast", "HEADING_4"),
        ("Ingredients", "HEADING_5"),
        ("1 slice bread", "NORMAL_TEXT"),
        ("Instructions", "HEADING_5"),
        ("Toast it.", "NORMAL_TEXT"),
        ("Source: example.com (https://x)", "NORMAL_TEXT"),
        ("-----", "NORMAL_TEXT"),
    ]
    requests = book.entry_requests(100, paragraphs)
    assert requests[0]["insertText"] == {
        "location": {"index": 100},
        "text": "Toast\nIngredients\n1 slice bread\nInstructions\nToast it.\n"
        "Source: example.com (https://x)\n-----\n",
    }
    ranges = [r["updateParagraphStyle"]["range"] for r in requests[1:]]
    assert ranges[0] == {"startIndex": 100, "endIndex": 106}
    assert ranges[1] == {"startIndex": 106, "endIndex": 118}
    assert len(ranges) == len(paragraphs)


def test_ingredient_lines_under_a_method_heading_are_ingredients() -> None:
    """F50d: Thick Oat-Cashew Yogurt's "Sweetening" group (after the method) was read as
    three steps, "1 Cup yogurt" among them."""
    blocks = [
        ("H4", "Thick Yogurt"), ("H5", "Ingredients"), ("P", "4 Cups (950g) water"),
        ("P", "1 Cup (100g) rolled oats"), ("H5", "Instructions"),
        ("P", "Blend oats and water for 1 minute."), ("P", "Stir in the culture and chill."),
        ("H6", "Sweetening"), ("P", "1 Cup yogurt"), ("P", "2 Tbsp agave"),
        ("P", "\u00bd tsp vanilla extract"), ("P", "-----"),
    ]  # fmt: skip
    yogurt = named(parse(blocks), "Thick Yogurt")
    assert [s.text for s in yogurt.steps] == [
        "Blend oats and water for 1 minute.", "Stir in the culture and chill.",
    ]  # fmt: skip
    assert yogurt.ingredients[-3:] == [
        Line("1 Cup yogurt", "Sweetening"), Line("2 Tbsp agave", "Sweetening"),
        Line("\u00bd tsp vanilla extract", "Sweetening"),
    ]  # fmt: skip


def test_a_method_group_with_real_steps_stays_steps() -> None:
    blocks = [
        ("H4", "Two Parts"), ("H5", "Ingredients"), ("P", "1 Cup flour"),
        ("H5", "Instructions"), ("P", "Mix the dough."), ("H6", "Glaze"),
        ("P", "2 Tbsp maple syrup, whisked with the sugar"), ("P", "Drizzle over the top."),
        ("P", "-----"),
    ]  # fmt: skip
    two = named(parse(blocks), "Two Parts")
    assert [(s.text, s.group) for s in two.steps][1:] == [
        ("2 Tbsp maple syrup, whisked with the sugar", "Glaze"), ("Drizzle over the top.", "Glaze"),
    ]  # fmt: skip


def test_a_notes_heading_with_its_colon_starts_notes() -> None:
    """F64b: 5 Minute Liquid Mozzarella's "Notes:" (a Heading 6 over a numbered list) was
    read as two more steps, "step 3 of 4 (Notes)"."""
    for heading in ("Notes:", "Tips -", "Recipe Notes", "Tip:"):
        blocks = [
            ("H4", "Liquid Mozzarella"), ("H5", "Ingredients"), ("P", "½ Cup cashews"),
            ("H5", "Instructions"), ("P", "1. Soak the cashews."), ("P", "2. Blend until smooth."),
            ("H6", heading), ("P", "3. Can add 1 tsp of garlic powder."),
            ("P", "4. For pizza: bake at 500 degrees."), ("P", "-----"),
        ]  # fmt: skip
        mozz = named(parse(blocks), "Liquid Mozzarella")
        assert [s.text for s in mozz.steps] == ["Soak the cashews.", "Blend until smooth."], heading
        assert mozz.notes[1:] == [
            "3. Can add 1 tsp of garlic powder.", "4. For pizza: bake at 500 degrees.",
        ], heading  # fmt: skip


def test_a_notes_line_typed_as_text_starts_notes() -> None:
    blocks = [
        ("H4", "Liquid Mozzarella"), ("H5", "Ingredients"), ("P", "½ Cup cashews"),
        ("H5", "Instructions"), ("P", "Blend until smooth."), ("P", "Notes:"),
        ("P", "Can add garlic powder."), ("P", "-----"),
    ]  # fmt: skip
    mozz = named(parse(blocks), "Liquid Mozzarella")
    assert [s.text for s in mozz.steps] == ["Blend until smooth."]
    assert mozz.notes == ["Notes:", "Can add garlic powder."]


# ----- F101h (bug #353): a note among the steps ----------------------------------------------


def stepped(*lines: str | tuple[str, str]) -> book.ParsedRecipe:
    blocks: list = [("H4", "Cake"), ("H5", "Ingredients"), ("P", "1 Cup flour"),
                    ("H5", "Instructions")]  # fmt: skip
    blocks += [line if isinstance(line, tuple) else ("P", line) for line in lines]
    return named(parse([*blocks, ("P", "-----")]), "Cake")


def test_bug_353_a_note_between_steps_is_under_the_step_before_it() -> None:
    for note, said in (
        ("*Note: Batter will be loose.", "Note: Batter will be loose."),
        ("**Note:** Batter will be loose.", "Note: Batter will be loose."),
        ("(Note: Batter will be loose.)", "(Note: Batter will be loose.)"),
    ):
        cake = stepped("Mix.", note, "Bake for 33 minutes.", ("H6", "Frosting"), "Whip.")
        assert cake.steps == [
            Line("Mix.", "", said), Line("Bake for 33 minutes."), Line("Whip.", "Frosting"),
        ], note  # fmt: skip
        assert cake.notes == []


def test_a_plain_note_goes_under_its_step_when_steps_follow_it() -> None:
    numbered = stepped("1. Mix.", "Note: It's loose.", "2. Bake.", "3. Cool.")
    assert numbered.steps == [Line("Mix.", "", "Note: It's loose."), Line("Bake."), Line("Cool.")]
    grouped = stepped("Mix.", "Note: It's loose.", ("H6", "Frosting"), "Whip.")
    assert grouped.steps == [Line("Mix.", "", "Note: It's loose."), Line("Whip.", "Frosting")]
    assert numbered.notes == grouped.notes == []


def test_notes_after_the_last_step_are_the_recipes() -> None:
    for note in ("*Note: It keeps 3 days.", "Note: It keeps 3 days."):
        cake = stepped("Mix.", "Bake.", note)
        assert (cake.steps, cake.notes) == (
            [Line("Mix."), Line("Bake.")],
            ["Note: It keeps 3 days."],
        )
    # the Pi's Aquafaba: a plain note, then more about the recipe, no step
    more = stepped("Boil.", "Note: Kombu helps.", "Stove-top: 4 hours.", "2 cups in all.")
    assert [s.text for s in more.steps] == ["Boil."]
    assert more.notes == ["Note: Kombu helps.", "Stove-top: 4 hours.", "2 cups in all."]
    listed = stepped("Boil.", "Notes:", "1. Dip it.", "2. Stir it.")
    assert [s.text for s in listed.steps] == ["Boil."]
    assert listed.notes == ["Notes:", "1. Dip it.", "2. Stir it."]


def test_a_steps_note_is_written_to_the_doc_as_it_is_read() -> None:
    steps = [Line("Mix.", "", "Note: It's loose."), Line("Bake.", "", "(Note: Hot.)"), Line("Eat.")]
    blocks = [("H1", "Cakes")] + [
        ({"HEADING_4": "H4", "HEADING_5": "H5"}.get(style, "P"), text)
        for text, style in book.entry_text("Cake", [Line("1 Cup flour")], steps, [], "")
    ]
    assert named(parse(blocks), "Cake").steps == steps


def test_only_a_recipe_with_a_steps_note_hashes_differently() -> None:
    plain = book.ParsedRecipe("k", "Cake", steps=[Line("Mix.")])
    noted = book.ParsedRecipe("k", "Cake", steps=[Line("Mix.", "", "Note: Loose.")])
    assert plain.content_hash() != noted.content_hash()
    assert '"note"' not in book.lines_json(plain.steps)
