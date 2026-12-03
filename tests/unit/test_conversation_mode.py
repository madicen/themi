"""CM1a, CV1: which messages are plain requests (`is_request`), so a remark gets the groups a
need said in passing may want; CV2: the words that take the last message's things back; CV8:
the agent's last guard on claims, which the tool-less chat's checks became."""

from __future__ import annotations

from datetime import UTC, datetime, time

import pytest

from themi.accounts import Member
from themi.accounts.models import Role
from themi.core.agent import UNBACKED, _claims, _drop_claims
from themi.standard.conversation_mode import UNDO, is_request

ERIN = Member(
    id=1, name="Erin", role=Role.ADMIN, telegram_user_id=1, quiet_start=time(22),
    quiet_end=time(7), daily_limit=3, pda_enabled=True, pda_strength=0, recovery_hours=1.0,
    tracking={}, created_at=datetime(2026, 11, 2, tzinfo=UTC),
)  # fmt: skip


@pytest.mark.parametrize(
    "text",
    [
        "add milk to the list",
        "Add oat milk",
        "please remind me tomorrow at 9 to call the vet",
        "remind me to text Sam",
        "can you put bin day on the calendar",
        "Could you move the dentist to Friday?",
        "Themi, cancel the plumber",
        "ok so mark the laundry done",
        "done with the dishes",
        "we're out of coffee",
        "I need to buy batteries",
        "don't let me forget the permission slip",
        "what's on my list?",
        "how's the laundry doing?",
        "is the dishwasher done",
        "what do I have tomorrow",
        "what's for dinner?",
        "Groceries. eggs",
        "Hardware: wood glue",
        "Feed Juneau",  # F39a, bug #194: the feeder's, never a list's
        "please dispense a portion for Merlin",
    ],
)
def test_requests_go_to_the_tool_agent(text: str) -> None:
    assert is_request(text, ["Hardware"])


@pytest.mark.parametrize(
    "text",
    [
        "long day, the kids were a lot",
        "ugh, I need to call the vet Thursday",
        "I should really clean the garage someday",
        "I'm so tired",
        "thanks, that helped",
        "do you ever think about how weird birds are?",
        "Sam's recital was lovely",
        "the meeting ran over again and I'm fried",
        "what a week",
    ],
)
def test_everything_else_is_chat(text: str) -> None:
    assert not is_request(text, ["Hardware"])


# F34a, bugs #178 and #179 (2026-11-06): these went to the tool-less chat, and nothing was
# done. A word about an open task with a change in it, body doubling, a question about what
# Themi can see, and an email rule all need the tools.
ERIN_OPEN = ["Go for a run", "Clean the bird cage", "Put the laundry away", "Walk dog"]


@pytest.mark.parametrize(
    "text",
    [
        "No run today. I plan to run 1.3 miles either tomorrow or Sunday",
        "Can we body double the bird cage?",
        "sit with me while I do the taxes",
        "let's do the dishes together",
        "Can you see the screenshot I sent?",
        "are you able to read pdfs",
        "I found the email. Future emails like that are mostly noise",
        "from now on mail from the HOA is important",
        "I'll do the laundry Sunday instead",
        "skipping the bird cage tonight",
    ],
)
def test_an_open_task_body_doubling_or_a_rule_goes_to_the_tools(text: str) -> None:
    assert is_request(text, ["Hardware"], ERIN_OPEN)


@pytest.mark.parametrize(
    "text",
    [
        "the run was lovely",
        "long day, the kids were a lot",
        "I should really clean the garage someday",
        "do you ever think about how weird birds are?",
        "Idk what to watch",
    ],
)
def test_a_remark_about_a_task_is_still_chat(text: str) -> None:
    assert not is_request(text, ["Hardware"], ERIN_OPEN)


# ----- F36a (ideas #185, #186): an add to a list and a correction to a draft rule --------

LISTS = ["Things to Buy", "Hardware"]


@pytest.mark.parametrize(
    "text",
    [
        "Things to research buy. VNS device",
        "Things to research buy. Washable dog bed",
        "things to maybe buy: a new kettle",
        "Things to buy someday. a hammock",
        "What are the things I need to research buy?",
        "what do I need to buy?",
        "anything to purchase this week?",
        "what are the things to get?",
    ],
)
def test_a_near_list_name_or_a_buying_question_goes_to_the_tools(text: str) -> None:
    assert is_request(text, LISTS)


@pytest.mark.parametrize(
    "text",
    [
        "I'd love to buy a boat someday",  # CM1c's: no list named
        "Things are rough. I'm tired",  # "things" alone isn't Things to Buy
        "Buying a house is so stressful",
        "that's too general",  # no draft open
    ],
)
def test_no_list_named_and_no_draft_stays_chat(text: str) -> None:
    assert not is_request(text, LISTS)


ERIN_921 = (
    "That rule is too general. Specifically for purchases that require research or are for "
    '"someday", track which user added them and only prompt that user to research/purchase '
    "those items, unless otherwise specified"
)


@pytest.mark.parametrize(
    "text",
    [ERIN_921, "that's too broad", "not quite, only for groceries", "That's not what I meant"],
)
def test_a_correction_while_a_draft_rule_is_open_goes_to_the_tools(text: str) -> None:
    assert is_request(text, LISTS, open_draft=True)
    assert not is_request("that's too broad", LISTS)


@pytest.mark.parametrize("text", ["Trauma list. Showering", "trauma list: forced eye contact"])
def test_x_list_names_the_one_list_starting_with_x(text: str) -> None:
    """F62a: her rule says "Trauma list. …" goes on that list; in chat mode it went to chat."""
    assert is_request(text, ["trauma processing notes", "Groceries"])


def test_x_list_with_two_lists_starting_with_x_stays_chat() -> None:
    assert not is_request("Trauma list. Showering", ["trauma one", "trauma two"])
    assert not is_request("Long day. Showering now", ["trauma processing notes"])


# F68a, idea #302: "You were supposed to look up the book" went to chat, which said it
# couldn't check the web. A lookup asked for anywhere goes to the tools.
@pytest.mark.parametrize(
    "text",
    [
        "You were supposed to look up the book, maybe tell me a bit about it",
        "can you find out if Costco's open",
        "ugh just look the recall up",
        "google the recipe for me",
        "search for kid-friendly hikes",
    ],
)
def test_f68a_a_lookup_asked_for_anywhere_goes_to_the_tools(text: str) -> None:
    assert is_request(text)


@pytest.mark.parametrize(
    "text",
    ["Ishmael by Daniel Quinn", "dinner by six would be nice", "I was wiped out by Tuesday"],
)
def test_f68a_a_named_thing_stays_chat_which_can_look_it_up(text: str) -> None:
    assert not is_request(text)


@pytest.mark.parametrize(
    "reply",
    [
        "I can't check the web for you myself, but you can usually find a good summary on "
        "Wikipedia, Goodreads, or the author's site.",  # reply 658, word for word
        "I'm not able to search online from here.",
        "I don't have access to the internet.",
    ],
)
def test_f68a_cant_look_it_up_becomes_the_offer(reply: str) -> None:
    from themi.core.wording import LOOK_UP_OFFER, offer_lookup  # CV1: moved to core

    assert offer_lookup(reply) == LOOK_UP_OFFER
    assert offer_lookup(f"That sounds heavy. {reply}") == f"That sounds heavy. {LOOK_UP_OFFER}"
    assert offer_lookup("That sounds heavy.") == "That sounds heavy."


# CV8: the chat reply's honesty checks (F66b, F67a) are the agent's last guard now, for
# whoever has the plain style on (as the chat's were for whoever had conversation mode). A
# reply with no tool behind it that claims a keep gets one more step, then is cut to the rest.
@pytest.mark.parametrize(
    "reply",
    ["I've got that noted.", "Saved.", "Done.", "Got it, added more aquaphor chapstick.",
     "That is quite a job to take on. Everything is held here for now.",
     "I'll remember that.", "Noted!",
     "I'll make a note of that so it's ready for when you want to tackle it.",
     "I'll jot that down for you.", "Making a note of it.", "I'll add that.",
     "Pests are no fun. I'll put it on the list.", "I'll write that down."],
)  # fmt: skip
def test_bug_295_299_a_keep_no_tool_made_is_cut(reply: str) -> None:
    assert _claims(reply, plain=True)
    said = _drop_claims(reply, plain=True).lower()
    for word in ("noted", "saved", "held", "remember", "added", "jot", "write"):
        assert word not in said


def test_a_reply_that_only_answers_isnt_a_claim() -> None:
    assert not UNBACKED.search("King sheets are on the list.")
    assert not _claims("Thanks, I'll keep that in mind.", plain=False)  # the style off
    assert (
        _drop_claims("That is quite a job to take on. Everything is held here.", plain=True)
        == "That is quite a job to take on."
    )


@pytest.mark.parametrize(
    "text",
    ["that wasn't a task", "No, that's not a task", "it isn't a to-do", "undo that",
     "take that off", "don't add that", "I didn't mean that as a task"],
)  # fmt: skip
def test_undo_words(text: str) -> None:
    assert UNDO.search(text)


@pytest.mark.parametrize("text", ["that was a task I loved", "undo the dishwasher's last cycle?"])
def test_not_undo(text: str) -> None:
    assert not UNDO.search(text)


def test_never_making_up_facts_holds_on_the_agents_path() -> None:
    """F30b (#160): "The Redwood City dentist is Dr. Evans, 650-555-0144" was made up by the
    tool-less chat. CV8: the agent's core rule says it, and facts come from its tools."""
    from themi.core.prompts import CORE_RULES

    assert any("Don't invent facts" in rule.text for rule in CORE_RULES)
