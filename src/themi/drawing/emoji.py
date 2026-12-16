"""An emoji for a household item, from the words of its title (Michael's idea #25), and
the emoji in a wall icon (F43b, idea #208: pictures show the emoji the wall shows).

The household list was the Cozyla pack's; it moved here so pictures can use it without
the pack. The wall keeps an icon as `czl_chores_emoji#_#paw_prints#_#🐾` (a chore) or
`czl_routine_emoji#_#pill#_#💊` (a routine); `routine_property_*` is one of its own
pictures, with no emoji.

A title the list has nothing for is a model's to pick (F98, `themi.standard.item_emoji`).
"""

from __future__ import annotations

import re

from themi.drawing.text import is_one_emoji

CHORE_ICON = "czl_chores_emoji#_#broom#_#🧹"  # Themi's default for a chore
ROUTINE_ICON = "routine_property_bed"  # and for a routine
SEPARATOR = "#_#"

# (words in the title, Unicode short name, emoji): the first that fits wins, so what a title
# is about goes before what's done to it (the cat's box before cleaning, buying or fixing).
# F98: a word's other endings match by themselves (`_forms`): "showers", "showering".
EMOJI: tuple[tuple[frozenset[str], str, str], ...] = tuple(
    (frozenset(words.split()), name, emoji)
    for words, name, emoji in (
        ("weigh", "balance_scale", "⚖️"),  # before the food and packages being weighed
        ("bird birds birdcage parrot cage", "parrot", "🦜"),
        ("cat cats litter litterbox kitty", "cat", "🐈"),
        ("dog dogs puppy", "dog", "🐕"),
        ("feeder feeders", "bowl_with_spoon", "🥣"),
        ("pill pills meds medicine medication vitamin vitamins dose", "pill", "💊"),
        ("bin bins trash garbage recycling rubbish compost", "wastebasket", "🗑️"),
        ("dishes dish dishwasher", "fork_and_knife_with_plate", "🍽️"),
        ("laundry washer dryer clothes fold folding", "basket", "🧺"),
        ("sheets bed beds pillow pillows", "bed", "🛏️"),
        ("diaper diapers pacifier pacifiers crib bassinet babysitter babysitting", "baby", "👶"),
        ("bathroom toilet", "toilet", "🚽"),
        ("shower", "shower", "🚿"),
        ("bath tub bathtub", "bathtub", "🛁"),
        ("plant plants garden weeds lawn mow mowing", "potted_plant", "🪴"),
        ("water", "droplet", "💧"),
        ("run running jog jogging", "person_running", "🏃"),
        ("exercise workout gym yoga stretch stretching", "person_lifting_weights", "🏋️"),
        ("tea coffee", "hot_beverage", "☕"),
        ("knife knives", "kitchen_knife", "🔪"),
        ("cook cooking dinner lunch breakfast meal bake baking", "cooking", "🍳"),
        ("grocery groceries shopping", "shopping_cart", "🛒"),
        ("car drive gas tire tires honda toyota prius", "automobile", "🚗"),
        ("flight flights airport", "airplane", "✈️"),
        ("call phone", "telephone_receiver", "📞"),
        ("prescription prescriptions pharmacy", "pill", "💊"),
        ("mail email letter", "envelope", "✉️"),
        ("package parcel cardboard", "package", "📦"),
        (
            "bill bills pay paying rent bank money tax taxes invoice refund insurance",
            "dollar_banknote",
            "💵",
        ),
        ("teeth floss dentist dental", "tooth", "🦷"),
        ("doctor dr vet checkup", "stethoscope", "🩺"),
        ("appointment", "calendar", "📅"),
        ("read reading books library", "books", "📚"),
        ("tutor tutoring homework worksheet", "pencil", "✏️"),
        ("baby", "baby", "👶"),
        ("bottles", "baby_bottle", "🍼"),
        ("pet pets", "paw_prints", "🐾"),
        ("food feed feeding", "bowl_with_spoon", "🥣"),
        ("battery batteries charge charger", "battery", "🔋"),
        ("pack unpack suitcase luggage", "luggage", "🧳"),
        ("gift gifts present presents birthday", "wrapped_gift", "🎁"),
        ("haircut", "scissors", "✂️"),
        ("lock", "locked", "🔒"),
        ("lightbulb bulb lamp", "light_bulb", "💡"),
        ("printer", "printer", "🖨️"),
        ("photo photos", "camera", "📷"),
        ("laptop computer", "laptop", "💻"),
        ("paperwork form forms enrollment", "memo", "📝"),
        (
            "clean cleaning vacuum sweep mop tidy dust declutter organize wipe scrub",
            "broom",
            "🧹",
        ),
        ("fix repair install plumber leak", "wrench", "🔧"),
        ("buy order", "shopping_cart", "🛒"),
    )
)
LEAST_STEM = 4  # letters left before "-ing" or "-ed": "caring" isn't about the car


def _forms(word: str) -> set[str]:
    """A title's word as it is and without its ending (F98): "showering" is also "shower",
    "mopping" "mop", "batteries" "battery"."""
    forms = {word}
    if word.endswith("ies"):
        forms.add(word[:-3] + "y")
    if word.endswith("s") and not word.endswith("ss"):
        forms.add(word[:-1])
    for ending in ("ing", "ed"):
        stem = word.removesuffix(ending)
        if stem == word:
            continue
        if len(stem) > 3 and stem[-1] == stem[-2]:
            forms.add(stem[:-1])  # mopping
        if len(stem) >= LEAST_STEM:
            forms |= {stem, stem + "e"}  # showering, organizing
    return forms


def fit(title: str) -> tuple[str, str] | None:
    words: set[str] = set()
    for word in re.findall(r"[a-z]+", title.lower()):
        words |= _forms(word)
    return next(((name, emoji) for keys, name, emoji in EMOJI if keys & words), None)


def one_emoji(text: str) -> str:
    """`text` when it's a single emoji the bundled font draws, else "" (F98: what a model
    answered goes on the wall and in pictures only then)."""
    text = text.strip()
    return text if is_one_emoji(text) else ""


def icon_emoji(icon: str) -> str:
    """The emoji in a wall icon, or "" when it has none."""
    parts = icon.split(SEPARATOR)
    return parts[2] if len(parts) == 3 and parts[0].endswith("_emoji") else ""


def item_emoji(title: str, icon: str = "", picked: str = "") -> str:
    """The emoji shown beside an item: the wall's icon when the family chose it, else one
    from the words of the title, else the one a model picked for it (F98), else none.
    Themi's own default stands only when nothing fits better (idea #25's rule)."""
    if chosen := chosen_emoji(icon):
        return chosen
    if found := fit(title):
        return found[1]
    return picked or (icon_emoji(icon) if icon == CHORE_ICON else "")


def chosen_emoji(icon: str) -> str:
    """The emoji in an icon the family chose: not one of Themi's defaults."""
    return "" if icon in ("", CHORE_ICON, ROUTINE_ICON) else icon_emoji(icon)
