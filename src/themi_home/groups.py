"""MP1: the home pack's groups on the Modules page (the core's are in themi.modules.groups)."""

from __future__ import annotations

from themi.accounts.setting import PageHeading
from themi.modules import icons
from themi.modules.groups import FAMILY_PAGES, HOUSE_HEADING, YOUR_DAY_HEADING, ModuleGroup
from themi_google.groups import CALENDAR_HEADING

KITCHEN_HEADING = PageHeading("Kitchen", 70)  # ST2: one heading on the Settings page

BODY_DOUBLING = ModuleGroup(
    "body_doubling",
    "Body doubling",
    "Themi keeps someone company through a task: steps, modes, music and pictures.",
    60,
    starter=("body_double", "guided_steps", "mode_chooser", "music_offers"),
    heading=YOUR_DAY_HEADING,
    tint="indigo",
    icon=icons.FAMILY,
)
COOKING = ModuleGroup(
    "cooking",
    "Cooking",
    "The family cookbook, cooking along on the cook screen, timers and grams.",
    70,
    starter=(
        "recipes",
        "recipe_groceries",
        "cooking",
        "cooking_timers",
        "recipe_ideas",
        "cookbook_save",
        "web_recipes",
        "gram_weights",
    ),
    heading=KITCHEN_HEADING,
    tint="orange",
    icon=icons.COOKING,
)
GROCERIES = ModuleGroup(
    "groceries",
    "Groceries and pantry",
    "The grocery list, what's in the pantry, and meals from it.",
    80,
    starter=("groceries", "pantry", "which_list", "buying", "meals"),
    heading=KITCHEN_HEADING,
    tint="green",
    icon=icons.SAFEWAY,
)
FRIDGE = ModuleGroup(  # FR1: shown because Leftovers is in it
    "fridge",
    "Fridge",
    "What's in the fridge and freezer to get to, and when it's best.",
    85,
    starter=("leftovers",),
    heading=KITCHEN_HEADING,
    tint="sky",
    icon=icons.FRIDGE,
)
MONEY = ModuleGroup(
    "money",
    "Money",
    "What the family spends, and takeout against its budget.",
    90,
    starter=("spending", "takeout"),
    heading=HOUSE_HEADING,
    pages=FAMILY_PAGES,
    tint="olive",
    icon=icons.SPENDING,
)
CHILDREN = ModuleGroup(  # KM3: a child in the household, by stage
    "children",
    "Children",
    "Help for the grown-ups with a child, from the baby logs on, one stage at a time.",
    115,
    starter=("children",),
    pages=FAMILY_PAGES,
    tint="rose",
    icon=icons.CHILDREN,
)
TRIPS = ModuleGroup(  # VA1: vacation mode
    "trips",
    "Trips",
    "Getting the house ready for a trip, a quiet house while you're away, and coming home.",
    125,
    starter=("trips",),
    heading=CALENDAR_HEADING,
    pages=FAMILY_PAGES,
    tint="cyan",
    icon=icons.TRIPS,
)
HOME = ModuleGroup(
    "home",
    "Home and devices",
    "Appliances and devices around the house, and keeping the home up.",
    120,
    starter=("appliances", "maintenance"),
    heading=HOUSE_HEADING,
    pages=FAMILY_PAGES,
    tint="apricot",
    devices=True,
    icon=icons.HOME,
)
