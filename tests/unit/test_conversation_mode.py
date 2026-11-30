"""CM1a: which messages get conversation mode's chat reply, and what that reply may say."""

from __future__ import annotations

from datetime import UTC, datetime, time

import pytest

from themi.accounts import Member
from themi.accounts.models import Role
from themi.standard.conversation_mode import CHAT_SYSTEM, build_chat_turn, honest, is_request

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


def test_a_claim_that_something_was_done_is_dropped() -> None:
    assert honest("I've added that to your list. Sounds like a long day.") == (
        "Sounds like a long day."
    )
    assert honest("Done! It's on the list.") != "Done! It's on the list."
    assert honest("I've added it.") == "Mm, I hear you."  # F36a: claims nothing
    assert honest("That sounds hard.") == "That sounds hard."


def test_the_chat_turn_has_no_energy_and_no_tools() -> None:
    member = ERIN
    turn = build_chat_turn(
        member,
        "long day",
        local_now=datetime(2026, 11, 5, 18, 30, tzinfo=UTC),
        timezone="America/Los_Angeles",
        modes=["burnout mode: nothing to do"],
        open_items=["Waiting on you: Archive 3 emails"],
    )
    assert "seems" not in turn and "energy" not in turn.lower()
    assert "Thursday 5 November 2026, 6:30 PM" in turn
    assert "Modes they're in: burnout mode" in turn
    assert "- Waiting on you: Archive 3 emails" in turn
    assert turn.endswith(f"{member.name} says:\nlong day")
    assert "tool" not in CHAT_SYSTEM.lower() and "json" in CHAT_SYSTEM.lower()  # told: no JSON


def test_chat_says_when_it_doesnt_know() -> None:
    """F30b (#160): "The Redwood City dentist is Dr. Evans, 650-555-0144" was made up."""
    from themi.standard.conversation_mode import CHAT_SYSTEM

    assert "Never make up names, phone numbers, addresses" in CHAT_SYSTEM
    assert "say so" in CHAT_SYSTEM and "places they could look" in CHAT_SYSTEM


def test_ideas_arent_places_to_look() -> None:
    """F34b, bug #180: "Idk what to watch" got "One place to look: old emails." The list of
    places to look is for a fact they've lost; ideas get ideas."""
    assert "If they've lost a fact" in CHAT_SYSTEM
    assert "When they want ideas (what to watch" in CHAT_SYSTEM
    assert "Not a list of places to look." in CHAT_SYSTEM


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


def test_a_reply_cut_to_nothing_doesnt_say_got_it() -> None:
    assert honest("I've added it.", "Things to research buy. VNS device") == (
        "I haven't put that anywhere yet. Want me to?"
    )
    assert honest("Done, it's on the list.", "long day") == "Mm, I hear you."
    assert "Got it." not in (honest("I've added it.", "remember the vet is closed Mondays"),)


@pytest.mark.parametrize("text", ["Trauma list. Showering", "trauma list: forced eye contact"])
def test_x_list_names_the_one_list_starting_with_x(text: str) -> None:
    """F62a: her rule says "Trauma list. …" goes on that list; in chat mode it went to chat."""
    assert is_request(text, ["trauma processing notes", "Groceries"])


def test_x_list_with_two_lists_starting_with_x_stays_chat() -> None:
    assert not is_request("Trauma list. Showering", ["trauma one", "trauma two"])
    assert not is_request("Long day. Showering now", ["trauma processing notes"])


@pytest.mark.parametrize(
    "reply",
    ["I've got that noted.", "Saved.", "Done.", "Got it, added more aquaphor chapstick.",
     "That is quite a job to take on. Everything is held here for now.",
     "I'll remember that.", "Noted!"],
)  # fmt: skip
def test_bug_295_a_chat_reply_never_claims_a_keep(reply: str) -> None:
    """F66b: "I've got that noted." to "we'll need to do laundry", with nothing kept."""
    said = honest(reply, "we'll need to do laundry at some point soon ish")
    for word in ("noted", "saved", "held", "remember", "added"):
        assert word not in said.lower()


@pytest.mark.parametrize(
    "reply",
    ["I'll make a note of that so it's ready for when you want to tackle it.",
     "I'll jot that down for you.", "Making a note of it.", "I'll add that.",
     "Pests are no fun. I'll put it on the list.", "I'll write that down."],
)  # fmt: skip
def test_bug_299_a_promise_to_keep_is_a_claim_too(reply: str) -> None:
    """F67a: "I'll make a note of that…" to "we need to spray the pestie", nothing kept."""
    said = honest(reply, "We need to spray the pestie around the house soon")
    for word in ("note", "jot", "add", "list", "write"):
        assert word not in said.lower().replace("anywhere", "")


def test_a_job_to_take_on_keeps_its_kind_words() -> None:
    reply = "That is quite a job to take on. Everything is held here for now."
    assert honest(reply, "At some point we need to clean the garage") == (
        "That is quite a job to take on."
    )


def test_burnout_words_say_nothing_is_held() -> None:
    from themi.standard.conversation_mode import MODE_WORDS

    assert "everything is held" not in MODE_WORDS["burnout"]
    assert "never say anything is held" in MODE_WORDS["burnout"]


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


def test_f68a_the_chat_no_longer_says_it_cant_see_the_web() -> None:
    from themi.standard.conversation_mode import CHAT_WEB

    assert "or the web" not in CHAT_SYSTEM and "web search" not in CHAT_SYSTEM
    assert "search_web" in CHAT_WEB and "say you can't search" in CHAT_WEB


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
    from themi.standard.conversation_mode import LOOK_UP_OFFER, offer_lookup

    assert offer_lookup(reply) == LOOK_UP_OFFER
    assert offer_lookup(f"That sounds heavy. {reply}") == f"That sounds heavy. {LOOK_UP_OFFER}"
    assert offer_lookup("That sounds heavy.") == "That sounds heavy."
