"""HH7: how Themi says "either of you", for any number of people.

`together(store)` is everyone who lives here; `together(store, ids)` a chosen few of them (HH6),
who are named, as "you" would take in everyone. The words are only said here: `make lint`
(`tools/check_words.py`) fails on them anywhere else in what a person reads.

    one:            "you"            "you"             "your list"
    two:            "either of you"  "both of you"     "both lists"
    three or more:  "any of you"     "all of you"      "everyone's lists"
    a chosen few:   "Ada or Cal"     "Ada and Cal"     "Ada's and Cal's lists"
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from themi.accounts import AccountStore


def and_list(names: list[str]) -> str:
    if len(names) <= 2:
        return " and ".join(names)
    return ", ".join(names[:-1]) + f" and {names[-1]}"


def or_list(names: list[str]) -> str:
    if len(names) <= 2:
        return " or ".join(names)
    return ", ".join(names[:-1]) + f" or {names[-1]}"


@dataclass(frozen=True)
class Together:
    names: tuple[str, ...]
    chosen: bool = False  # some of the household, so they're named

    def _by_number(self, one: str, two: str, more: str) -> str:
        return one if len(self.names) <= 1 else two if len(self.names) == 2 else more

    @property
    def alone(self) -> bool:
        """There's nobody else: nothing to say about who."""
        return len(self.names) <= 1

    @property
    def any_of_you(self) -> str:
        if self.chosen:
            return or_list([*self.names])
        return self._by_number("you", "either of you", "any of you")

    @property
    def all_of_you(self) -> str:
        if self.chosen:
            return and_list([*self.names])
        return self._by_number("you", "both of you", "all of you")

    @property
    def you_all(self) -> str:
        """As a subject or an object: "I've asked you both"."""
        if self.chosen:
            return and_list([*self.names])
        return self._by_number("you", "you both", "you all")

    @property
    def any_of_them(self) -> str:
        """For the model, about the people it's talking with."""
        if self.chosen:
            return or_list([*self.names])
        return self._by_number("them", "either of them", "any of them")

    @property
    def all_of_them(self) -> str:
        if self.chosen:
            return and_list([*self.names])
        return self._by_number("them", "both of them", "all of them")

    @property
    def lists(self) -> str:
        """Whose lists it's on: "on both lists"."""
        if self.chosen:
            whose = and_list([f"{n}'s" for n in self.names]) or "nobody's"
            return f"{whose} {'list' if len(self.names) <= 1 else 'lists'}"
        return self._by_number("your list", "both lists", "everyone's lists")

    @property
    def heading(self) -> str:
        """Over what any of you can do; alone, there's no "you" to tell apart."""
        return "Chores" if self.alone and not self.chosen else sentence(self.any_of_you)


def together(store: AccountStore, people: Collection[int] | None = None) -> Together:
    """The words for everyone here, or for only these."""
    adults = [m for m in store.list_members() if not m.is_child]
    if people is None:
        return Together(tuple(m.name for m in adults))
    some = [m for m in adults if m.id in people]
    return Together(tuple(m.name for m in some), chosen=len(some) < len(adults))


def sentence(words: str) -> str:
    """With a capital, for a heading."""
    return words[:1].upper() + words[1:]
