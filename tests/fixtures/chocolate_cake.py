"""F101g: the Pi's Chocolate Cake (bugs #346, #347, #349 and #354): two parts, with cocoa, milk
and vanilla in both, and the lines each of its steps uses."""

from __future__ import annotations

from dataclasses import replace

from themi_home.cookbook import Line
from themi_home.recipes import Recipe

C, F = "For the Cake", "Katy's Frosting"
CHOCOLATE = (
    [
        ("1 cup non-dairy milk (240 grams)", C), ("1 tbsp apple cider vinegar", C),
        ("2 tsp vanilla extract", C), ("2 1/2 cups all purpose flour", C),
        ("2 cups vegan cane sugar", C), ("1 cup cocoa powder", C), ("2 tsp baking powder", C),
        ("1 1/2 tsp baking soda", C), ("1 1/2 tsp salt", C),
        ("1 1/2 cups boiling hot water", C), ("3/4 cup neutral oil", C),
        ("1 1/2 cups dairy free butter", F), ("1 cup unsweetened cocoa powder", F),
        ("5 cups powdered sugar", F), ("4 Tbsp. non-dairy milk", F), ("2 tsp vanilla extract", F),
    ],
    [
        ("Preheat the oven to 350\u00b0F and prep two 9\u2033 cake pans with nonstick spray or "
         "vegan butter and parchment paper. Combine non-dairy milk, apple cider vinegar, and "
         "vanilla extract to make vegan buttermilk. Set aside.", C),
        ("Use a large bowl (*one with a spout) and whisk together the flour, sugar, cocoa powder, "
         "baking powder, baking soda, and salt. Carefully add boiling water, oil, and vegan "
         "buttermilk (vinegar mixture from Step 1). Mix with a spatula until just combined.", C),
        ("*Note: Batter will be loose and thin but this is 100% supposed to be this way.", C),
        ("evenly split up the cake batter into the prepared pans and bake them together for about "
         "33 - 37 minutes (start checking at 30 minutes) or until a toothpick in the center comes "
         "out clean. Let cool for 15 minutes in the pans, then remove and let cool to room temp "
         "before frosting.", C),
        ("In the bowl of my Kitchenaid, cream together butter and cocoa powder.",
         "For the Frosting"),
        ("Add about 150 grams of the sugar, mix on low. Add 2 Tbsp. of soy milk. Add the vanilla "
         "and remaining 1 tablespoon of soy milk.", "For the Frosting"),
    ],
)  # fmt: skip
USES = {0: [0, 1, 2], 1: [3, 4, 5, 6, 7, 8, 9, 10], 2: [], 3: [], 4: [11, 12], 5: [13, 14, 15]}


def chocolate_cake(recipe: Recipe) -> Recipe:
    """The recipe given, with the cake's words."""
    lines, steps = (tuple(Line(*line) for line in part) for part in CHOCOLATE)
    return replace(recipe, name="Chocolate Cake", ingredients=lines, steps=steps)
