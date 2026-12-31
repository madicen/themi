"""NY7: what a child who talks at the wall hears about the ball drop on New Year's Eve.

Matched plainly, with no model, and true whenever she asks. She hears how long it is and never
what time that is, unless she asks the time itself: that's always answered truly. Whether it's
really midnight is answered with whose midnight it is, or left for her guardians if they'd rather,
who then hear of it once that night. Her words go in that one message and nowhere else.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from themi import clock
from themi.accounts import Child, Member
from themi.channels.outbox import Priority
from themi.localtime import time_words
from themi_home import asked_a_grown_up
from themi_home.new_year_drop import CHILDREN, Drop, state

if TYPE_CHECKING:
    from themi_home.children import Children
    from themi_home.new_year import NewYear
    from themi_home.school_talk import HerTalk

ASKED_KIND = "new_year_asked"

_NEW = r"(?:the )?new year(?!'?s? (?:eve|day|resolution|party))(?:'?s)?"
_IT = rf"(?:(?:the )?(?:real |actual )?midnight|{_NEW}|20\d\d)"
_SURE = r"(?:(?:really|actually|truly|even|already|the|real|our|a) )*"
_NOW = r"(?: (?:yet|now|already|here|really|for real|in real life|tonight|outside|today))*"
_FALL = r"(?:drop|fall|come down|go down|dropping|falling|coming down|going down|start|starting)"
_SHOW = r"(?:the |our )?(?:(?:new year'?s? )?ball(?: drop)?|fireworks|countdown)"
WHEN = re.compile(
    rf"\b(?:when|what time)(?:'s| is| does| do| will| are| can)? {_SHOW}(?: (?:is|be|going to))*"
    rf"(?: {_FALL})?$|"
    rf"\bhow (?:long|much longer|many (?:more )?minutes)(?: is it| left)?"
    rf"(?: (?:until|till|til|to|for|before))? {_SHOW}\b|"
    rf"\b(?:is|will) {_SHOW} (?:going to )?{_FALL}(?: (?:soon|now|yet))?$"
)
REALLY = re.compile(
    rf"\b(?:is|isn't|was|wasn't)(?: it| this| that)(?: not)? {_SURE}{_IT}{_NOW}$|"
    rf"\b(?:it|this|that)(?:'s| is| isn't|'s not| is not| was| wasn't)(?: not)? "
    rf"{_SURE}{_IT}{_NOW}$|"
    rf"\b(?:is|was) (?:this|that|the|our)?(?: one)? ?{_IT} "
    rf"(?:real|fake|pretend|true|early|here|over)\b|"
    rf"\b(?:is|was) (?:this|that|it) (?:a |the )?(?:real|fake|pretend) (?:one|midnight|{_NEW}|ball|"
    rf"ball drop|countdown)\b|"
    rf"\b(?:has|did) {_IT} (?:come|came|start|started|happen|happened|begin|begun)\b|"
    rf"\bdid (?:we|i) miss {_IT}|"
    rf"\b(?:when(?:'s| is)?(?: it)?|how (?:long|much longer)(?: is it)?"
    rf"(?: (?:until|till|til|to))?) (?:the )?(?:really |actually )?{_IT}{_NOW}$"
)  # fmt: skip
LOOKS_BACK = re.compile(r"\b(?:was|wasn't|did)\b")
TIME = re.compile(r"\bwhat time is it\b|\bwhat(?:'s| is) the (?:real )?time\b|"
                  r"\btell me the time\b|\bwhat time it is\b")  # fmt: skip


class NewYearChildren:
    """Her side of the wall's mic (`HerTalk.intents`), on the night."""

    def __init__(
        self,
        new_year: NewYear,
        children: Children,
        talk: HerTalk,
        clock_hidden: Callable[[datetime], bool],
    ) -> None:
        self.new_year = new_year
        self.children = children
        self.talk = talk
        self.clock_hidden = clock_hidden
        self.services = new_year.services
        self.db = new_year.services.store.db

    def install(self) -> None:
        self.talk.intents.insert(0, self.intent)

    def intent(self, child: Child, plain: str) -> str | None:
        """None on any other day, and for what isn't about this."""
        year = self.new_year.year()
        if year is None:
            return None
        plain = plain.replace("\u2019", "'")
        now = clock.now()
        if TIME.search(plain):
            return f"It's {self.new_year.at(now)}." if self.clock_hidden(now) else None
        settings = self.new_year.settings()
        if WHEN.search(plain) and (settings.early_drop or settings.midnight_drop):
            return self.new_year.told_child()
        if REALLY.search(plain):
            return self._really(child, plain, year, now)
        return None

    # ----- "is it really midnight?" -------------------------------------------------------

    def _really(self, child: Child, plain: str, year: int, now: datetime) -> str:
        ours = next((d for d in self.new_year.drops() if d.kind == CHILDREN), None)
        here = self.new_year.today().month == 1
        if here and (ours is None or not LOOKS_BACK.search(plain)):
            return f"It's {year + 1} here now."
        if ours is None:
            return "Not yet. Midnight comes later tonight."
        if self.new_year.settings().asked_really == "ask":
            return self._left(child, year, now)
        return self._whose(ours, now, "came later" if here else "comes later tonight")

    @staticmethod
    def _whose(drop: Drop, now: datetime, later: str) -> str:
        """Whose midnight the children's is, and that ours is another."""
        phase = state(drop, now).phase
        down = phase in ("landed", "over")
        # one that waits has no minute of its own to name a city by
        city = drop.city(now) if phase not in ("waiting", "gone") else None
        if city is None:
            before = "" if down or phase == "gone" else "Not yet. "
            return f"{before}This one's our own midnight. The one on the clock {later}."
        if not down:
            return f"Not yet. The ball lands at midnight in {city.name}. Ours {later}."
        minute = now.astimezone(UTC).replace(second=0, microsecond=0)
        if minute == drop.at.astimezone(UTC).replace(second=0, microsecond=0):
            return f"It's midnight in {city.name}. Ours {later}."
        return f"It was midnight in {city.name} when the ball came down. Ours {later}."

    def _left(self, child: Child, year: int, now: datetime) -> str:
        """The one answer, and word to her guardians, once that night."""
        guardians = self.children.guardians(child.id)
        first = self.db.one(
            "SELECT 1 FROM new_year_asked WHERE child_id = ? AND year = ?", (child.id, year)
        )
        if guardians and first is None:
            self.db.execute(
                "INSERT INTO new_year_asked (child_id, year) VALUES (?, ?)", (child.id, year)
            )
            words = self.talk.said_as

            async def tell() -> None:
                await self._tell(child, guardians, words, now)

            self.talk.after.append(tell)
        return asked_a_grown_up.left_for(guardians)

    async def _tell(self, child: Child, guardians: list[Member], words: str, at: datetime) -> None:
        when = time_words(at.astimezone(self.new_year.zone()).time())
        for guardian in guardians:
            await self.services.outbox.send(
                guardian, asked_a_grown_up.told(child, guardian, guardians, when, words),
                priority=Priority.NORMAL, kind=ASKED_KIND,
            )  # fmt: skip
