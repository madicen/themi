"""SY6: "Read me a story", from a child who talks at the wall (`HerTalk.intents`).

Matched plainly, with no model. It opens the stories to choose from, at the times the wall's own
button is there, and reads nothing by itself.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from themi.accounts import Child
from themi_home.stories import ASKED, ON_WALL

if TYPE_CHECKING:
    from themi_home.school_talk import HerTalk
    from themi_home.stories import Stories

_STORY = r"(?:a|another|one more) (?:(?:little|short|new|nice) )?story(?: about .+)?"
_PLEASE = r"(?:(?:hey |hi )?themi )?(?:please )?(?:(?:can|could|will|would) you (?:please )?)?"
# The whole of what was said: "tell me the story of the vacuum" isn't this
ASKS = re.compile(
    rf"{_PLEASE}(?:"
    rf"(?:read|tell|play)(?: (?:me|us))? {_STORY}|"
    rf"(?:can|could|may) (?:i|we) (?:please )?(?:have|hear|get|listen to) {_STORY}|"
    rf"(?:i|we) (?:want|would like|'?d like|wanna)(?: to)?(?: (?:hear|have|listen to))? {_STORY}|"
    rf"{_STORY}|story ?time"
    rf")(?: (?:please|now|themi|today))*"
)


def asks(said: str) -> bool:
    plain = re.sub(r"[^\w' ]", " ", said.casefold().replace("\u2019", "'"))
    plain = " ".join(plain.split()).replace("i'd", "i 'd").replace("we'd", "we 'd")
    return ASKS.fullmatch(plain) is not None


class StoryAsked:
    def __init__(self, stories: Stories, talk: HerTalk) -> None:
        self.stories = stories
        self.talk = talk

    def install(self) -> None:
        self.talk.intents.insert(0, self.intent)

    def intent(self, child: Child, plain: str) -> str | None:
        if not asks(plain):
            return None
        if not self.stories.out():
            return "There are no stories on the wall just now."
        self.talk.opens = ON_WALL + ASKED
        return "Here are the stories. Which one?"
