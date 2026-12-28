"""Conversation mode (CM1a), reworked by CV1-CV4 and CV8 (the Themi Conversation Mode Plan).

Each person can turn it on for themselves (`/chat on`, or My settings). Since CV1 every
message, remark or request, goes to the agent with tools; the tool-less chat reply and its
background sidecar (CM1a-c) are gone (CV8). With the switch on:

- A message that isn't a plain request (`is_request`) may be a need said in passing, so it
  also gets the groups such a need may want (`statement_groups`, CV1/CV3).
- Replies are plain (CV4): the style goes in the turn's context, and a reply that only
  sympathises gets one more step, then becomes a one-tap question.
- "that wasn't a task" or "undo that" takes back what their last message made (CV2).

The family group always has the agent's usual routing.

Rollout (`THEMI_CONVERSATION_MODE`): "trial" lets `/chat on` turn it on for whoever asks,
and the website's switch shows only to people who have it on; "on" shows the switch to
everyone; "off" turns it off for all.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, ClassVar

from themi import clock
from themi.accounts import Member
from themi.accounts.preferences import Preferences
from themi.accounts.setting import setting
from themi.channels.events import Button, InboundEvent
from themi.channels.outbox import Priority
from themi.core import keys
from themi.localtime import to_utc_iso
from themi.modules import STAYS_HOME, Module, ModuleContext, Said, icons
from themi.modules.groups import YOUR_DAY
from themi.standard.lists import name_key

if TYPE_CHECKING:
    from themi.core.services import Services

log = logging.getLogger(__name__)

ROLLOUTS = ("off", "trial", "on")
THINGS_TO_BUY_NAME = "Things to Buy"
ON_TEXT = (  # CV4: what the switch means now
    "Plain replies are on: I do it or answer it, and skip the filler. /chat off goes back."
)
OFF_TEXT = "Plain replies are off: back to how I usually answer."
STATUS_TEXT = {
    True: "Plain replies are on. /chat off goes back to how I usually answer.",
    False: "Plain replies are off. /chat on turns them on: I do it or answer it, no filler.",
}
# CV4 (Erin's #314, #315): the reply style while it's on, said in the turn's context.
PLAIN_STYLE = (
    "plain replies, no filler: every reply reports what was done, answers what they asked "
    "(from the tools or the web, never made up), or asks one question that moves things on. "
    "Never a reply that is only sympathy or acknowledgement ('That sounds stressful', 'I "
    "hear you', 'What a nice way to spend time'); a short kind word only beside one of those"
)
# A reply that is only that. Checked when no tool ran and it asks nothing.
PLATITUDE = re.compile(
    r"\b(?:that|it) (?:sounds|must be|seems) (?:so |really |like |a )*(?:stressful|hard|"
    r"tough|lovely|nice|great|heavy|a lot|frustrating|exhausting|overwhelming|fun|relaxing)"
    r"|\bi hear you\b|\bi(?:'m| am) (?:so |really )?sorry (?:you|to hear|that)\b"
    r"|\bi'?m listening\b"
    r"|\b(?:what|such) a (?:nice|lovely|great|good) (?:way|idea|choice|thing)\b"
    r"|\bthat(?:'s| is) (?:quite )?a (?:big )?(?:job|lot|classic choice)\b"
    r"|\b(?:can|will) really stick with you\b|^\W*(?:mm+|ah|aw+)\b",
    re.IGNORECASE,
)
PLATITUDE_NOTE = (
    "(Themi's note: that reply only sympathises. Their style is plain replies: do what their "
    "message needs with the tools, answer it, or ask one question that moves it on.)"
)
ONE_TAP_TEXT = "Want me to make that a task, or leave it?"
ONE_TAP_KIND = "one_tap"
LEFT_TEXT = "Left it: nothing kept."
NOT_OFFERED_TEXT = "Conversation mode isn't available on this server."
# CV2 (CM1c's undo, on the agent's path): "that wasn't a task" or "undo that" takes back
# what their last message made, within the hour.
UNDO = re.compile(
    r"^\W*(?:no[,.!]?\s+)?(?:that|this|it)(?:'s| is| was)(?:n't| not)\s+(?:a |meant as a )?"
    r"(?:task|thing|to-?do)\b"
    r"|^\W*undo (?:that|it)\b|^\W*take (?:that|it) (?:off|back)\b"
    r"|^\W*(?:i )?didn'?t mean (?:that|it) as a task\b|^\W*don'?t (?:add|track) that\b",
    re.IGNORECASE,
)
UNDO_WITHIN = timedelta(hours=1)
UNDONE_TEXT = "Taken back: {what}."
NOTHING_TO_UNDO_TEXT = "Your last message didn't make anything, so there's nothing to take back."
USAGE_TEXT = "/chat on, /chat off, or /chat to see which it is."
COMMAND_HELP = "Conversation mode: /chat on, /chat off"
# CV1: a statement ("Juneau is basically out of food", "at some point we need to clean the
# garage") may need these, though its words pick none of them.
STATEMENT_GROUPS = frozenset({"lists", "calendar", "web", "schedules"})  # CV3: importance

# A message asking Themi to do something: a verb of doing at its start (after "please",
# "can you" and the like), or a question about what Themi keeps track of.
_LEAD = r"^\s*(?:(?:hey|ok|okay|so|and|also|oh|um)[,!]?\s+)*(?:themi[,:!]?\s+)?(?:please\s+)?"
_POLITE = (
    r"(?:(?:can|could|would|will) you\s+(?:please\s+)?|please\s+|i(?:'d| would) like you to\s+)"
)
DOING = (
    r"add|put|remind|schedule|book|mark|tick|check off|cross off|complete|cancel|delete|"
    r"remove|move|reschedule|order|buy|set|start|stop|turn|pause|resume|snooze|assign|give|"
    r"hand|tell|send|archive|text|email|reply|make time|block|clear|undo|change|rename|"
    r"show|list|find|look up|search|google|plan|log|note|track|record|done|finished|cook|bake|"
    r"feed|dispense"  # F39a, bug #194: "Feed Juneau" is the feeder's, never a list's
)
REQUEST = re.compile(
    _LEAD + rf"(?:{_POLITE})?(?:{DOING})\b"
    rf"|\b{_POLITE}(?:{DOING})\b"
    r"|\bremind me\b|\bdon'?t let me forget\b|\bput (?:it|that|them|this) on\b"
    r"|\b(?:i|we) need (?:to buy|more|some)\b|\bwe(?:'re| are) (?:out of|low on)\b"
    r"|\b(?:put|add) [^.?!]{1,60}\b(?:on|to) (?:the|my|our)\b"
    r"|\brecipes?\b|\bcookbook\b"  # RC1b: a recipe is looked up, never made up
    # F66c, bug #297: the time elsewhere is worked out by time_in, never guessed
    r"|\bwhat(?:'s| is) the time (?:in|there)\b|\bwhat time is it (?:in|there|over)\b"
    r"|\bis it (?:late|early|night|morning|evening|daytime) (?:in|there)\b"
    r"|\btime difference\b|\btime zone\b"
    # F68a, idea #302: "You were supposed to look up the book" went to chat, which said it
    # couldn't check the web. A lookup asked for anywhere in the message is a request.
    r"|\blook (?:\w+ ){0,3}up\b|\bfind out\b|\bsearch (?:for|online|the web)\b|\bgoogle\b",
    re.IGNORECASE,
)
# A question about the household's own state needs the tools (F20b: the laundry is looked
# up each time, never said from memory).
QUESTION = re.compile(
    r"\?|^\s*(?:what|when|where|which|who|whose|how|is|are|did|do|does)\b", re.IGNORECASE
)
HOUSEHOLD = re.compile(
    r"\b(?:list|lists|task|tasks|chore|chores|plate|todo|to-do|calendar|schedule|event|"
    r"appointment|reminder|reminders|laundry|washer|dryer|dishwasher|vacuum|robot|feeder|"
    r"feeders|litter|email|emails|inbox|bill|bills|grocer\w*|pantry|cart|safeway|"
    r"meal|dinner|lunch|breakfast|routine|check-?in|due|overdue|approval|"
    r"buy|purchase|things to get)\b"  # F36a: "what do I need to buy?" reads the list
    r"|\bwhat(?:'s| is| do (?:i|we) have)\b[^.!?]*\b(?:today|tonight|tomorrow|this week)\b",
    re.IGNORECASE,
)
# F34a, bug #179: "can we body double the bird cage?" went to chat, and no session started.
_TOGETHER = r"(?:(?:can|could|shall|should) we\s+|let'?s\s+)"
TOGETHER = re.compile(rf"\b{_TOGETHER}(?:{DOING}|do|go|get|try|tackle|work on)\b", re.IGNORECASE)
BODY_DOUBLE = re.compile(
    r"\bbody[- ]?doubl\w*|\bsit with me\b|\bkeep me company\b|\bpomodoro\b"
    r"|\bstep by step\b|\bdo (?:it|this|that) with me\b|\bwork with me\b",
    re.IGNORECASE,
)
# A question about what Themi itself can do or see (reply 320: "Can you see the screenshot
# I sent?") is answered by the tool agent, which knows what it has.
ABILITY = re.compile(
    r"\b(?:can|could) you (?:see|read|hear|open|look at|view|check)\b|\bare you able to\b",
    re.IGNORECASE,
)
# An email or settings rule (reply 332: "Future emails like that are mostly noise" became a
# remembered fact, not the sender's level).
RULE = re.compile(
    r"\bfrom now on\b|\b(?:in|for) (?:the )?future\b|\bfuture (?:e-?mails?|mail|messages)\b"
    r"|\b(?:e-?mails?|mail) (?:like (?:that|this|those|these)|from)\b|\bgoing forward\b",
    re.IGNORECASE,
)
# F34a, bug #178: "No run today. I plan to run ... tomorrow or Sunday" names an open task
# and a change to it, so it goes to the tools; "the run was lovely" doesn't.
CHANGE = re.compile(
    r"\b(?:today|tomorrow|tonight|later|skip\w*|not|no|instead|move[ds]?|plan(?:ning)? to|"
    r"weekend|next week|this week|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b",
    re.IGNORECASE,
)
# F36a, idea #185: "That rule is too general. Specifically for ..." while her draft was open
# went to chat, and the draft kept its broader wording.
CORRECTION = re.compile(
    r"\brule\b|\btoo (?:general|broad|vague|narrow|strict)\b|\bspecifically\b|\bonly for\b"
    r"|\binstead\b|\bnot quite\b|\bthat'?s not what i meant\b|\bnot what i meant\b",
    re.IGNORECASE,
)
# F36a: the message looked like something to keep, so a reply cut to nothing says nothing
# was done ("Got it." sounded like a yes).
TITLE_FILLER = frozenset(
    "for the and with from away out off get put take make clean call check do set up go "
    "into onto some our my your her his their".split()
)


def _title_words(title: str) -> list[str]:
    return [w for w in name_key(title).split() if len(w) > 2 and w not in TITLE_FILLER]


def names_open_task(text: str, titles: Sequence[str]) -> bool:
    """Does the message name one of their open tasks or routine items, with a change to it?"""
    if not titles or not CHANGE.search(text):
        return False
    words = name_key(text).split()
    for title in titles:
        for key in _title_words(title):  # "run" in "running", "laundry" in "laundry's"
            if any(w.startswith(key) and len(w) - len(key) <= 3 for w in words):
                return True
    return False


LIST_PREFIX = re.compile(r"^\s*([\w' ]{2,40})\s*[.:]\s+\S")  # F21a: "Groceries. milk"
GROCERY_NAMES = ("groceries", "grocery", "grocery list", "shopping", "shopping list")
# F36a: words a near list name keeps for F36b to read ("Things to research buy").
SOMEDAY_WORDS = frozenset({"research", "someday", "later"})


def near_list_name(prefix: str, name: str) -> bool:
    """ "Things to research buy" names Things to Buy: every word of the name over two letters
    is in the prefix, in order, with other words between allowed."""
    wanted = [w for w in name_key(name).split() if len(w) > 2]
    if not wanted:
        return False
    words = iter(name_key(prefix).split())
    return all(any(w == key for w in words) for key in wanted)


def list_named_for(prefix: str, names: Sequence[str]) -> str | None:
    """F62a: "trauma list" names the one list whose name starts with "trauma" (a person's
    own rule says "Trauma list. …" goes there). Two lists starting that way: neither."""
    words = name_key(prefix).split()
    if len(words) < 2 or words[-1] != "list":
        return None
    start = words[:-1]
    found = [n for n in names if name_key(n).split()[: len(start)] == start]
    return found[0] if len(found) == 1 else None


def offered(services: Services, member: Member) -> bool:
    """Is the website's switch shown to this member?"""
    rollout = services.conversation_rollout
    return rollout == "on" or (
        rollout == "trial"
        and services.store.preferences(member.id, ConversationPreferences).conversation_mode
    )


def is_request(
    text: str,
    list_names: Sequence[str] = (),
    open_titles: Sequence[str] = (),
    *,
    open_draft: bool = False,
) -> bool:
    """Does the message ask Themi to do or look up something? Those go to the tool agent.
    `open_draft`: they have a draft rule open, so a correction to it goes too (F36a)."""
    if open_draft and CORRECTION.search(text):
        return True
    if REQUEST.search(text) or TOGETHER.search(text) or BODY_DOUBLE.search(text):
        return True
    if ABILITY.search(text) or RULE.search(text) or names_open_task(text, open_titles):
        return True
    if HOUSEHOLD.search(text) and QUESTION.search(text):
        return True
    prefix = LIST_PREFIX.match(text)
    if prefix is None:
        return False
    said = prefix.group(1).strip().lower()
    names = {n.strip().lower() for n in (*list_names, *GROCERY_NAMES)}
    return (
        said in names
        or any(near_list_name(said, n) for n in list_names)
        or list_named_for(said, list_names) is not None
    )


SENTENCE = re.compile(r"(?<=[.!?])\s+")


class ConversationPreferences(Preferences):
    """CR7b1: their own conversation mode switch (CM1a)."""

    module: ClassVar[str] = "conversation_mode"
    conversation_mode: bool = setting(
        False,
        "Plain replies: Themi does it or answers it, no filler",
        'Said in passing counts: "we need to clean the garage" goes on your lists.',
        row="phrasing",
    )

    @classmethod
    def on_form(cls, services: Any, member: Member) -> set[str] | None:
        """CM1a: the switch is on the page only for whom it's offered."""
        return {"conversation_mode"} if offered(services, member) else set()


class ConversationMode:
    PLATITUDE_NOTE = PLATITUDE_NOTE  # CV4: read by the agent through the service
    ONE_TAP_TEXT = ONE_TAP_TEXT

    def __init__(self, services: Services) -> None:
        self.services = services

    def install(self) -> None:
        s = self.services
        s.provide(keys.conversation, self)
        s.text_group_sources.append(self.statement_groups)  # CV1
        s.button_handlers[ONE_TAP_KIND] = self.on_one_tap  # CV4
        if s.conversation_rollout == "on":
            s.add_command("/chat", self.on_command, COMMAND_HELP)
        else:  # in a trial it's there for whoever knows it, off the command menu
            s.commands["/chat"] = self.on_command

    # ----- the switch ---------------------------------------------------------------------

    def is_on(self, member: Member) -> bool:
        return (
            self.services.conversation_rollout != "off"
            and self.services.store.preferences(
                member.id, ConversationPreferences
            ).conversation_mode
        )

    def set(self, member: Member, on: bool) -> Member:
        store = self.services.store
        store.save_preferences(member, member.id, ConversationPreferences, conversation_mode=on)
        return store.get_member(member.id)

    async def on_command(self, member: Member, argument: str) -> None:
        word = argument.strip().lower()
        if self.services.conversation_rollout == "off":
            text = NOT_OFFERED_TEXT
        elif word in ("", "status"):
            text = STATUS_TEXT[
                self.services.store.preferences(
                    member.id, ConversationPreferences
                ).conversation_mode
            ]
        elif word in ("on", "start", "yes"):
            self.set(member, True)
            text = ON_TEXT
        elif word in ("off", "stop", "no"):
            self.set(member, False)
            text = OFF_TEXT
        else:
            text = USAGE_TEXT
        await self.services.outbox.send(member, text, priority=Priority.REPLY)

    # ----- the turn -----------------------------------------------------------------------

    # ----- CV4: the plain style ------------------------------------------------------------

    def style(self, member: Member, *, in_group: bool = False) -> str:
        """The reply style for their turn's context, while the switch is on."""
        return PLAIN_STYLE if not in_group and self.is_on(member) else ""

    @staticmethod
    def is_platitude(reply: str) -> bool:
        """Only sympathy or acknowledgement: no question, and every sentence filler."""
        sentences = [s for s in SENTENCE.split(reply.strip()) if s.strip()]
        return (
            bool(sentences)
            and "?" not in reply
            and all(PLATITUDE.search(s) or len(s.split()) <= 3 for s in sentences)
            and any(PLATITUDE.search(s) for s in sentences)
        )

    def one_tap_buttons(self) -> list[Button]:
        return [
            Button("Make it a task", "reply", {"text": "Make that a task for me, no date"}),
            Button("Leave it", ONE_TAP_KIND, {"action": "leave"}),
        ]

    async def on_one_tap(self, event: InboundEvent) -> None:
        member = self.services.store.get_member(event.member.id)
        await self.services.outbox.send(member, LEFT_TEXT, priority=Priority.REPLY)

    def wants_undo(self, text: str) -> bool:
        return bool(UNDO.search(text))

    async def undo(self, member: Member) -> str:
        """CV2: take back what their message before this one made, if it was within the
        hour: tasks they made are cancelled, a one-off they ticked is opened again, and
        list items they added come off. Read from the tables, so it needs no record of its
        own."""
        s = self.services
        said = s.store.db.query(
            "SELECT created_at FROM message_log WHERE member_id = ? AND direction = 'in' "
            "AND kind IN ('chat', 'transcript') ORDER BY id DESC LIMIT 2",
            (member.id,),
        )
        if len(said) < 2:
            return NOTHING_TO_UNDO_TEXT
        at = datetime.fromisoformat(said[1]["created_at"])  # message_log keeps local time
        if at < clock.now() - UNDO_WITHIN:
            return NOTHING_TO_UNDO_TEXT
        since = to_utc_iso(at)[:19]  # to the second, in UTC as the other tables keep it
        taken: list[str] = []
        board = s.maybe(keys.taskboard)
        if board is not None:
            for row in s.store.db.query(
                "SELECT id, title, status FROM tasks WHERE created_by = ? "
                "AND substr(created_at, 1, 19) >= ? "
                "AND status = 'open' ORDER BY id",
                (member.id, since),
            ):
                await board.cancel(row["id"], member)
                taken.append(f'"{row["title"]}"')
            for row in s.store.db.query(
                "SELECT id FROM tasks WHERE substr(completed_at, 1, 19) >= ? "
                "AND status = 'done' AND (assignee = ? OR assignee IS NULL OR shared = 1) "
                "ORDER BY id",
                (since, member.id),
            ):
                task = await board.reopen(row["id"])  # one-offs only
                if task.status == "open":
                    taken.append(f'"{task.title}" is open again')
        lists = s.maybe(keys.lists)
        if lists is not None:
            for row in s.store.db.query(
                "SELECT i.id, i.name, l.name AS list FROM list_items i "
                "JOIN lists l ON l.id = i.list_id WHERE i.added_by = ? "
                "AND substr(i.added_at, 1, 19) >= ? "
                "AND i.done = 0 ORDER BY i.id",
                (member.id, since),
            ):
                item = next(
                    (i for nl in lists.visible(member) for i in nl.items if i.id == row["id"]),
                    None,
                )
                if item is not None:
                    lists.remove(item)
                    taken.append(f"{row['name']} (off {row['list']})")
        if not taken:
            return NOTHING_TO_UNDO_TEXT
        log.info("Undo for member %s took back %s", member.id, taken)
        return UNDONE_TEXT.format(what=", ".join(taken))

    def statement_groups(self, member: Member, text: str) -> set[str]:
        """CV1: with conversation mode on, a message that isn't a plain request may be a
        need said in passing, so it gets the groups for tasks' neighbours (lists, Things to
        Buy, the calendar, the web). A request keeps the groups its words pick, and with the
        mode off routing is as before."""
        if not self.is_on(member) or not text.strip() or is_request(text, self._list_names()):
            return set()
        return set(STATEMENT_GROUPS & set(self.services.tools.group_names()))

    def _open_titles(self, member: Member) -> list[str]:
        """Their open tasks' and routine items' titles (F34a)."""
        s = self.services
        titles = (
            [t.title for t in s.get(keys.taskboard).open_for(member)]
            if s.maybe(keys.taskboard)
            else []
        )
        if s.maybe(keys.routines) is not None:
            for routine in s.get(keys.routines).of(member):
                titles += [i.title for i in s.get(keys.routines).items(routine)]
        return titles

    def _list_names(self) -> list[str]:
        rows = self.services.store.db.query("SELECT name FROM lists")
        names = [r["name"] for r in rows]
        if self.services.maybe(keys.buying) is not None and THINGS_TO_BUY_NAME not in names:
            names.append(THINGS_TO_BUY_NAME)  # made on first use (L2a): named before then
        return names


class ConversationModeModule(Module):
    """CM1, CV1-CV4: conversation mode's switch, the plain style and undo."""

    name = "conversation_mode"
    title = "Conversation mode"
    group = YOUR_DAY
    icon = icons.CHAT
    summary = "Plain replies: Themi does it or answers it, and what's said in passing counts."
    outside = STAYS_HOME
    sample = (
        Said("we're out of dish soap and I'm heading out", me=True),
        Said("Added dish soap to Things to Buy."),
        Said("thanks", me=True),
    )
    preferences = ConversationPreferences

    def install(self, ctx: ModuleContext) -> None:
        ctx.provide(ConversationMode(ctx.services)).install()
