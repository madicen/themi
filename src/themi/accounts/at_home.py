"""TP6: Themi's own fixed text, for a home that isn't a family.

It's written for a family ("the family calendar") and said through `at_home(store, ...)`, or
`| at_home` in a template. Where the template's `words` aren't "family", what's everyone's is
"shared" and the Family page is People. Only Themi's own words go through it, never a person's.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from themi.accounts import AccountStore

FAMILY = "family"
_SAID = tuple(
    (re.compile(was), now)
    for was, now in (
        (r"\bthe Family page\b", "the People page"),
        (r"\bin the Family row\b", "in everyone's row"),
        (r"\b([Tt])he family cookbook\b", r"\1he cookbook"),
        (r"^Family cookbook\b", "Cookbook"),
        (r"\bthe family's own recipes\b", "your own recipes"),
        (r"\bthe family's recipes from their\b", "your recipes from your"),
        (r"\ba recipe the family liked\b", "a recipe you liked"),
        (r"\b([Ww])hat the family calls\b", r"\1hat people here call"),
        (r"\bthe family's (?=list\b)", "the shared "),
        (r"\bisn't one of the family's sign-in addresses\b", "isn't a sign-in address here"),
        (r"\bbetween the family\b", "between the people here"),
        (r"\b([Tt])he family's\b", r"\1he shared"),
        (r"\b([Tt])he family (?=\w)", r"\1he shared "),
        (r"\bFamily to-do\b", "Shared to-do"),
        (r"\ba family to-do\b", "a shared to-do"),
        (r"\ba family (?=group\b)", "a shared "),
        (r"\bfrom the family\b", "from the people here"),
        (r"\bwith the family\b", "with everyone here"),
        (r"\bon family\b", "on the shared one"),
        (r"^Family$", "Everyone"),
    )
)


def at_home(store: AccountStore, text: str) -> str:
    if store.home_words == FAMILY:
        return text
    for was, now in _SAID:
        text = was.sub(now, text)
    return text
