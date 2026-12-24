"""SN6: how the family does Christmas for each child, and what Themi says when she asks.

Her guardians choose, on a page of their own or in chat: he's coming (to start), she's in on
it, or he's not for them. Themi never tells a child that he's real, or that he isn't. Asked at
the wall, the answer is the same fixed sentence whoever asks and whatever was chosen, matched
plainly with no model, and her guardians hear that she asked, at most once a week. Her words
go in that one message to them and nowhere else.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.accounts import Child, Member, NotFound, PermissionDenied
from themi.channels.outbox import Button, Priority
from themi.core.tools import Proposal, ToolContext, ToolFailed, staged_tool
from themi.localtime import time_words, to_utc_iso
from themi_home import keys
from themi_home.santa_side import BUTTON, CATEGORY, EXECUTOR, SIDE_KIND

if TYPE_CHECKING:
    from themi_home.children import Children
    from themi_home.santa import Santa

COMING, IN_ON_IT, NOT_OURS = "coming", "in", "not_ours"
CHOICES = {  # written with "she", and said in her pronouns
    COMING: "He's coming",
    IN_ON_IT: "She's in on it",
    NOT_OURS: "Not for us",
}
CHOSEN = "Choose how the family does Christmas for a child"
KEPT = "how your family does Christmas"
HER_WORDS = {  # what her privacy page says from 13
    COMING: "he's coming",
    IN_ON_IT: "you're in on it",
    NOT_OURS: "he's not for you",
}
SAYS_WHICH = 13 * 12  # months
AGAIN_AFTER = timedelta(days=7)
MAX_SAID = 200

_HIM = r"(?:santa(?: claus)?|father christmas|saint nick|st\.? nick)"
_PARENTS = (
    r"(?:my |our |your )?(?:mum|mom|mummy|mommy|mama|dad|daddy|papa|parents?|grown-?ups?|you guys)"
)
_PRESENTS = r"(?:the |my |our )?(?:presents?|gifts?|toys?|stockings?)"
REAL = re.compile(
    rf"\bis {_HIM}(?: \w+)?(?: \w+)? (?:real|true|fake|pretend|alive|made[- ]up|a lie|a story)\b|"
    rf"\b{_HIM}(?:'s| is| isn't| is not|'s not)(?: \w+)? "
    r"(?:real|fake|pretend|made[- ]up|a lie|just a story)\b|"
    rf"\b(?:does|do) {_HIM} (?:really |actually )?exist\b|"
    rf"\b(?:is there|there's|there is|there isn't)(?: really| actually| no| any| a)* {_HIM}\b|"
    rf"\bbelieve in {_HIM}\b|"
    rf"\bis {_HIM}(?: \w+)?(?: \w+)? {_PARENTS}\b|"
    rf"\bis it(?: \w+)? {_PARENTS}(?: and {_PARENTS})? (?:who|that|buying|bringing|putting)\b|"
    rf"\b(?:are|is) {_PARENTS}(?: \w+)?(?: and {_PARENTS})? {_HIM}\b|"
    rf"\b(?:do|does|did) {_PARENTS}(?: and {_PARENTS})?(?: \w+)? "
    rf"(?:buy|bring|bought|put|get|got|leave|wrap|fill)(?: out)? {_PRESENTS}|"
    rf"\bwho(?:'s| is)? (?:really |actually )?(?:{_HIM}|brings? {_PRESENTS}|buys? {_PRESENTS}|"
    rf"puts? (?:out )?{_PRESENTS}|fills? {_PRESENTS})|"
    rf"\b{_HIM} (?:does|do)(?:n't| not) exist\b"
)
WHERE = re.compile(
    rf"\bwhere(?:'s| is| has)? {_HIM}|\bwhere(?:'s| is) (?:the )?(?:sleigh|reindeer)|"
    rf"\b(?:is|has) {_HIM} (?:in|at|near|over|on|coming|left|here|there|been|close|nearly|"
    rf"yet|flying)\b|\bwhen (?:does|is|will|do) {_HIM}|\bhow (?:far|long|close) .*\b{_HIM}"
)


class SantaChildren:
    """Her family's choice, and her side of the wall's mic (`HerTalk.intents`)."""

    def __init__(self, santa: Santa, children: Children) -> None:
        self.santa = santa
        self.children = children
        self.services = santa.services
        self.db = santa.services.store.db

    def install(self) -> None:
        side = self.santa.side
        side.lets_in = self.in_on_it
        side.on_child = self.on_button
        side.child_change = self.change
        self.children.keeps("santa", self._kept)
        self.children.links.append(lambda child: [("Christmas", f"{PAGE}?child={child.id}")])
        school = self.services.maybe(keys.school_jobs)
        if school is not None and school.talk is not None:
            school.talk.intents.insert(0, self.intent)

    # ----- the choice ---------------------------------------------------------------------

    def _row(self, child_id: int) -> dict[str, Any]:
        found = self.db.one("SELECT * FROM santa_children WHERE child_id = ?", (child_id,))
        return found or {}

    def choice(self, child_id: int) -> str:
        return self._row(child_id).get("choice") or COMING

    def _set(self, child_id: int, **columns: Any) -> None:
        self.db.execute("INSERT OR IGNORE INTO santa_children (child_id) VALUES (?)", (child_id,))
        sets = ", ".join(f"{c} = ?" for c in columns)
        self.db.execute(
            f"UPDATE santa_children SET {sets} WHERE child_id = ?", (*columns.values(), child_id)
        )

    def change(self, by: Member, child_id: int, choice: str) -> str:
        """A guardian's choice (through the trust tiers): what Themi says of it."""
        if choice not in CHOICES:
            raise ValueError("no such choice")
        if not self.children.can_act_for(by.id, child_id):
            raise PermissionDenied("Only a child's guardians can change that.")
        self._set(child_id, choice=choice, set_by=by.id, set_at=to_utc_iso(clock.now()))
        return self.said(self.children.get(child_id), choice)

    @staticmethod
    def said(child: Child, choice: str) -> str:
        name = child.called
        if choice == IN_ON_IT:
            return f"{name}'s in on it. " + child.spoken(
                "You can put her name on one of Santa's jobs. I won't message her, and the wall "
                "answers her as before."
            )
        if choice == NOT_OURS:
            return f"Not for {name}, then. " + child.spoken(
                "If she asks me where Santa is, I won't say."
            )
        return f"He's coming, for {name}. " + child.spoken("If she asks where he is, I'll say.")

    def in_on_it(self, name: str, asker: Member) -> Member | None:
        """The child of theirs with that name, if she's in on it."""
        child = self.children.by_name(name)
        if child is None or not self.children.can_act_for(asker.id, child.id):
            return None
        return (
            self.santa.services.store.get_member(child.id)
            if self.choice(child.id) == IN_ON_IT
            else None
        )

    def _kept(self, child: Child) -> list[str]:
        choice = self._row(child.id).get("choice")
        if choice is None:
            return []
        if child.age_months(self.santa.today()) >= SAYS_WHICH:
            return [f"{KEPT}: {HER_WORDS[choice]}"]
        return [KEPT]

    # ----- what she asks ------------------------------------------------------------------

    def intent(self, child: Child, plain: str) -> str | None:
        plain = plain.replace("\u2019", "'")
        if REAL.search(plain):
            return self._asked(child, plain)
        if WHERE.search(plain):
            return None if self.choice(child.id) == NOT_OURS else self.santa.told()
        return None

    def _asked(self, child: Child, plain: str) -> str:
        """The one answer, and word to her guardians."""
        guardians = self.children.guardians(child.id)
        if not guardians:
            return "Good question, and one for your grown-ups."
        names = [g.name for g in guardians]
        whom = f"{', '.join(names[:-1])} or {names[-1]}" if len(names) > 1 else names[0]
        answer = f"Good question, and one for {whom}. I'll let them know you asked."
        talk = self.services.get(keys.school_jobs).talk
        now, told = clock.now(), self._row(child.id).get("told_at")
        if told is None or now - datetime.fromisoformat(told) >= AGAIN_AFTER:
            self._set(child.id, told_at=to_utc_iso(now))
            words = (talk.said_as or plain)[:MAX_SAID]

            async def tell() -> None:
                await self._tell(child, words, answer, guardians, now)

            talk.after.append(tell)
        return answer

    async def _tell(
        self, child: Child, words: str, answer: str, guardians: list[Member], at: datetime
    ) -> None:
        when = time_words(at.astimezone(self.santa.zone()).time())
        for guardian in guardians:
            others = [g.name for g in guardians if g.id != guardian.id]
            left = " and ".join(["you", *others])
            asks = child.spoken("What should I go by when she asks about him?")
            await self.services.outbox.send(
                guardian,
                f"{child.called} asked me something at the wall, and I left it for {left}.\n"
                f"{when}: \u201c{words}\u201d\nI said: \u201c{answer}\u201d\n"
                f"I told {child.spoken('her')} neither yes nor no. {asks}",
                priority=Priority.NORMAL, kind=SIDE_KIND,
                buttons=[
                    Button(
                        child.spoken(label), BUTTON, {"op": "child", "child": child.id, "to": to}
                    )
                    for to, label in CHOICES.items()
                ],
            )  # fmt: skip

    async def on_button(self, member: Member, payload: dict[str, Any]) -> str:
        child_id, to = int(payload["child"]), str(payload["to"])
        try:
            self.children.get(child_id)
        except NotFound:
            return "I can't find that child here."
        if not self.children.can_act_for(member.id, child_id):
            return "Only a child's guardians can change that."
        return await self.santa.side.asked(member, "child", CHOSEN, child=child_id, to=to)


PAGE = "/children/christmas"


@staged_tool(
    "santa_child",
    "For a child's guardian: how the family does Christmas for that child, which is what Themi "
    "goes by when the child asks about Santa. choice: 'coming' (he's coming), 'in' (the child's "
    "in on it, and can have a job: \"Wren's in on it now\", 'she knows about Santa'), 'not_ours' "
    "(the family doesn't do Santa). Themi says what happened itself.",
    {
        "child": {"type": "string", "description": "The child's name"},
        "choice": {"type": "string", "enum": list(CHOICES)},
    },
)
async def santa_child(ctx: ToolContext, args: dict[str, Any]) -> Proposal:
    found = ctx.services.maybe(SantaChildren)
    if ctx.member.is_child or found is None:
        raise ToolFailed("That's for a child's guardians.")
    ctx.services.get(keys.santa).side.keep_off_the_wall(ctx.member, ctx.request_text)
    child = found.children.by_name(str(args["child"]))
    if child is None:
        raise ToolFailed(f"There's no child called {args['child']} here.")
    if not found.children.can_act_for(ctx.member.id, child.id):
        why = "Only a child's guardians can change that."
        raise ToolFailed(why, reply=why)
    choice = str(args["choice"])
    names = {n.casefold() for n in (child.name, child.nickname) if n}
    asked = any(n in ctx.request_text.casefold() for n in names)
    return Proposal(
        CATEGORY, CHOSEN, EXECUTOR, {"op": "child", "child": child.id, "to": choice},
        requested=asked, said=found.said(child, choice),
    )  # fmt: skip
